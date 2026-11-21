import os
import json
import boto3
from dotenv import load_dotenv

load_dotenv()


client = boto3.client(
    "bedrock_runtime",
    region_name=os.getenv("AWS_REGION"),
    aws_access_key_id=os.getenv("AWS_ACCESS_KEY_ID"),
    aws_secret_access_key=os.getenv("AWS_SECRET_ACCESS_KEY")
)


embedding_response = client.invoke_model(
    modelId=os.getenv("invoke_model"),
    body=json.dumps({
        "inputText": "Hello Amazon Bedrock",
        "dimensions": 1024,
        "normalize": True
    }),
    contentType="application/json",
    accept="application/json"
    )
embedding_data = json.loads(
    embedding_response["body"].read()
)
print(f"Embedding dimension: {len(embedding_data["embedding"])}")


chat_response = client.invoke_model(
    modelId=os.getenv("BEDROCK_CHAT_MODEL"),
    messages=[
        {
            "role": "user",
            "content": [
                {"text": "explain RAG in one sentence"}
            ]
        }
    ],
    inferenceConfig={"maxTokens": 200}
)
print(f"Amazon Nova Lite Chat response: {chat_response["output"]["message"]["content"][0]["text"]}")
