import os

import anthropic

api_key = os.environ.get("ANTHROPIC_API_KEY")

if not api_key:
    raise RuntimeError("Set ANTHROPIC_API_KEY before running this script")

client = anthropic.Anthropic(api_key=api_key)

response = client.messages.create(
    model="claude-haiku-5-5",
    max_tokens=1500,
    system="You are a concise enterprise AI solution architect.",
    messages=[
        {
            "role": "user",
            "content": "Explain the main components of a RAG system.",
        }
    ],
)

for block in response.content:
    if block.type == "text":
        print(block.text)

print("Input tokens:", response.usage.input_tokens)
print("Output tokens:", response.usage.output_tokens)
print("Stop reason:", response.stop_reason)
