"""兼容接口适配层。SDK只在真实调用时导入，离线功能无需密钥。"""
from evaluation_types import ModelReply, RequestFailure


def make_answerer(api_key, prompt, model='deepseek-flash', base_url='https://api.deepseek.com'):
    from openai import OpenAI, APIError
    client = OpenAI(api_key=api_key, base_url=base_url, timeout=60.0, max_retries=0)

    def answer_fn(question):
        try:
            response = client.chat.completions.create(
                model=model,
                messages=[{'role': 'system', 'content': prompt},
                          {'role': 'user', 'content': question['question']}],
                max_tokens=256,
                extra_body={'thinking': {'type': 'disabled'}}
            )
        except APIError as error:
            raise RequestFailure(type(error).__name__,
                                 fatal=getattr(error, 'status_code', None) in (401, 403)) from None
        if not response.choices:
            raise RequestFailure('MissingChoices')
        if response.choices[0].finish_reason == 'length':
            raise RequestFailure('TruncatedAnswer')
        served_model = getattr(response, 'model', None)
        served_model = served_model if isinstance(served_model, str) else None
        usage = getattr(response, 'usage', None)
        measured = {}
        for field in ('prompt_tokens', 'completion_tokens', 'total_tokens'):
            value = getattr(usage, field, None)
            if type(value) is int and value >= 0:
                measured[field] = value
        return ModelReply(response.choices[0].message.content, served_model, measured or None)

    return answer_fn
