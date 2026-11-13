import os
from openai import OpenAI

api_key = os.environ.get("DEEPSEEK_API_KEY")

if not api_key:
    raise ValueError("请先在运行配置中设置 DEEPSEEK_API_KEY")

client = OpenAI(
    api_key=api_key,
    base_url="https://api.deepseek.com",
    timeout=60.0,
    max_retries=0
)

response = client.chat.completions.create(
    model="deepseek-flash",
    messages=[
        {
            "role": "system",
            "content": "请解答逻辑题，只输出最终答案中的人名，不要添加解释或标点。"
        },
        {
            "role": "user",
            "content": "小林比小陈早到，小陈比小周早到。谁最晚到？"
        }
    ],
    max_tokens=256,
    extra_body={"thinking": {"type": "disabled"}}
)

answer = response.choices[0].message.content
print("模型原始回答：", repr(answer))