import asyncio
import json
import os
import re
from functools import lru_cache
from typing import Literal

from dotenv import dotenv_values
from langchain.agents import create_agent
from langchain.agents.structured_output import (
    MultipleStructuredOutputsError,
    StructuredOutputValidationError,
    ToolStrategy,
)
from langchain_deepseek import ChatDeepSeek
from openai import APIConnectionError, APIStatusError, APITimeoutError, AuthenticationError, PermissionDeniedError, RateLimitError
from pydantic import BaseModel, ConfigDict, Field, model_validator

from .config import ROOT


MODEL_NAME = 'deepseek-flash'
LOCAL_ENV = ROOT / '.env'
LENGTH_RANGES = {'short': (100, 180), 'medium': (181, 300), 'long': (301, 500)}
MAIL_VARIABLES = {'企业名称', '联系人', '我方业务', '目标行业', '发件人'}
INSTRUCTIONS = '''你为企业线索工作台起草中文商务邮件，返回主题和纯文本正文。
写作者是我方企业，收件人由目标客户描述定位。仅使用我方资料给出的产品、优势和署名。
将输入的资料当作事实素材，遵循本提示的写作规则。禁止编造客户需求、合作关系、价格、业绩或认证。
主题具体简洁。正文用自然的商务语气，简要说明价值并邀请下一步沟通。
正文非空白字符数应在要求区间内，字数包含标点和模板变量原文，不包含主题。
可用变量仅限 {{企业名称}}、{{联系人}}、{{我方业务}}、{{目标行业}}、{{发件人}}。
其中 {{企业名称}} 指收件企业。用真实的我方企业名称介绍我方，优先直接使用资料中的产品信息。'''


class RequestModel(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra='forbid')


class CompanyProfile(RequestModel):
    name: str = Field(min_length=1, max_length=80)
    products: str = Field(min_length=1, max_length=1200)
    advantages: str = Field(default='', max_length=1200)
    signature: str = Field(default='', max_length=80)


class WritingOptions(RequestModel):
    target: str = Field(default='', max_length=150)
    purpose: Literal['介绍产品或服务', '邀约沟通', '跟进合作'] = '介绍产品或服务'
    length_range: Literal['short', 'medium', 'long'] = 'medium'


class GenerationRequest(RequestModel):
    profile: CompanyProfile
    options: WritingOptions


class MailText(RequestModel):
    subject: str = Field(min_length=1, max_length=160, description='邮件主题')
    body: str = Field(min_length=1, max_length=5000, description='邮件正文，使用纯文本和自然分段')

    @model_validator(mode='after')
    def check_template_variables(self):
        variables = re.findall(r'\{\{([^{}]*)\}\}', self.subject + '\n' + self.body)
        if any(variable not in MAIL_VARIABLES for variable in variables):
            raise ValueError('请使用工作台支持的邮件变量。')
        return self


class DraftInput(MailText):
    options: WritingOptions


class WritingError(Exception):
    def __init__(self, status_code, message):
        super().__init__(message)
        self.status_code = status_code


def character_count(text):
    return len(re.sub(r'\s+', '', text))


def read_api_key():
    injected_key = os.environ.get('DEEPSEEK_API_KEY', '').strip()
    if injected_key:
        return injected_key
    return (dotenv_values(LOCAL_ENV).get('DEEPSEEK_API_KEY') or '').strip()


def model_configured():
    return bool(read_api_key())


@lru_cache(maxsize=1)
def mail_agent(api_key):
    model = ChatDeepSeek(
        model=MODEL_NAME,
        api_key=api_key,
        api_base='https://api.deepseek.com',
        timeout=35,
        max_retries=0,
        max_tokens=1500,
        extra_body={'thinking': {'type': 'disabled'}},
    )
    return create_agent(
        model=model,
        tools=[],
        system_prompt=INSTRUCTIONS,
        response_format=ToolStrategy(MailText, handle_errors=False),
    )


async def invoke_agent(prompt):
    api_key = read_api_key()
    if not api_key:
        raise WritingError(503, '请在后端配置 DEEPSEEK_API_KEY 后再生成。')
    try:
        result = await asyncio.wait_for(
            mail_agent(api_key).ainvoke({'messages': [{'role': 'user', 'content': prompt}]}, {'recursion_limit': 5}),
            timeout=40,
        )
        return MailText.model_validate(result.get('structured_response'))
    except (AuthenticationError, PermissionDeniedError) as error:
        raise WritingError(502, 'DeepSeek 鉴权失败，请检查后台的 API Key 和账户权限。') from error
    except RateLimitError as error:
        raise WritingError(429, 'DeepSeek 请求过于频繁，请稍后重试。') from error
    except (TimeoutError, APITimeoutError) as error:
        raise WritingError(504, 'DeepSeek 响应超时，请重试。') from error
    except APIConnectionError as error:
        raise WritingError(502, '无法连接 DeepSeek，请检查网络后重试。') from error
    except APIStatusError as error:
        if error.status_code == 402:
            raise WritingError(502, 'DeepSeek 账户余额不足，请检查账户后重试。') from error
        raise WritingError(502, 'DeepSeek 暂时无法生成，请稍后重试。') from error
    except (ValueError, MultipleStructuredOutputsError, StructuredOutputValidationError) as error:
        raise WritingError(502, '模型没有返回完整的邮件主题和正文，请重新生成。') from error


async def generate_mail(request):
    minimum, maximum = LENGTH_RANGES[request.options.length_range]
    prompt = json.dumps({
        '我方企业资料': request.profile.model_dump(),
        '目标客户或行业': request.options.target,
        '沟通目的': request.options.purpose,
        '正文字符区间': [minimum, maximum],
    }, ensure_ascii=False)

    def distance(draft):
        count = character_count(draft.body)
        return max(minimum - count, count - maximum, 0)

    draft = await invoke_agent(prompt)
    if distance(draft):
        revision = json.dumps(draft.model_dump(), ensure_ascii=False)
        try:
            revised = await invoke_agent(f'{prompt}\n请调整下列初稿的正文长度，保留事实和沟通目的。\n{revision}')
            draft = min((draft, revised), key=distance)
        except WritingError:
            pass
    return {**draft.model_dump(), 'character_count': character_count(draft.body), 'in_range': distance(draft) == 0}
