"""兼容接口适配层。SDK只在真实调用时导入，离线功能无需密钥。"""
from evaluation_types import ModelReply, RequestFailure


def make_answerer(api_key, prompt, model='deepseek-flash', base_url='https://api.deepseek.com',
                  *, thinking='disabled', max_tokens=256):
    if thinking not in ('enabled', 'disabled', 'per-trial'):
        raise ValueError('thinking参数无效')
    if type(max_tokens) is not int or not 1 <= max_tokens <= 393216:
        raise ValueError('max_tokens超出接口允许范围')
    from openai import OpenAI, APIError
    client = OpenAI(api_key=api_key, base_url=base_url, timeout=60.0, max_retries=0)

    def answer_fn(question):
        system_prompt = prompt(question) if callable(prompt) else prompt
        mode = question['thinking_mode'] if thinking == 'per-trial' else thinking
        if mode not in ('enabled', 'disabled'):
            raise ValueError('请求计划中的推理模式无效')
        try:
            response = client.chat.completions.create(
                model=model,
                messages=[{'role': 'system', 'content': system_prompt},
                          {'role': 'user', 'content': question['question']}],
                max_tokens=max_tokens,
                extra_body={'thinking': {'type': mode}}
            )
        except APIError as error:
            raise RequestFailure(type(error).__name__,
                                 fatal=getattr(error, 'status_code', None) in (401, 403)) from None
        if not response.choices:
            raise RequestFailure('MissingChoices')
        served_model = getattr(response, 'model', None)
        served_model = served_model if isinstance(served_model, str) else None
        usage = getattr(response, 'usage', None)
        measured = {}
        for field in ('prompt_tokens', 'completion_tokens', 'total_tokens'):
            value = getattr(usage, field, None)
            if type(value) is int and value >= 0:
                measured[field] = value
        details = getattr(usage, 'completion_tokens_details', None)
        reasoning_tokens = getattr(details, 'reasoning_tokens', None)
        if type(reasoning_tokens) is int and reasoning_tokens >= 0:
            measured['reasoning_tokens'] = reasoning_tokens
        fingerprint = getattr(response, 'system_fingerprint', None)
        fingerprint = fingerprint if isinstance(fingerprint, str) else None
        finish_reason = response.choices[0].finish_reason
        reasoning = getattr(response.choices[0].message, 'reasoning_content', None)
        reasoning_observed = bool(reasoning) if isinstance(reasoning, str) else None
        reply = ModelReply(response.choices[0].message.content, served_model, measured or None,
                           finish_reason, fingerprint, reasoning_observed)
        if finish_reason == 'length':
            raise RequestFailure('TruncatedAnswer', reply=reply)
        return reply

    return answer_fn
