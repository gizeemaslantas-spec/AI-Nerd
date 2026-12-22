import os
import asyncio
import functools
import requests
import html
from openai import OpenAI
from config import MODEL, DEBUG, EMBED_MODEL, IMAGE_MODEL
from credentials import ai_key
from fastembed import TextEmbedding
_ai = OpenAI(api_key=ai_key, base_url="https://api.groq.com/openai/v1")

reddit_headers = {
    "User-Agent": "AI-Nerd/2.0 (Nerdlabs AI)"
}



async def generate_response(messages, tools=None, tool_choice=None, model=MODEL, channel_id=None, instructions=None, effort=None, user=None):
    from types import SimpleNamespace

    loop = asyncio.get_event_loop()

    if DEBUG:
       print(f"Generating Groq response with model: {model}, channel: {channel_id}")

    source_messages = list(messages)

    if instructions:
        source_messages.insert(0, {
            "role": "developer",
            "content": instructions
        })

    
    
    fixed_messages = []
    pending_tool_calls = []
    pending_assistant_content = None

    def flush_assistant():
        nonlocal pending_tool_calls, pending_assistant_content

        if pending_tool_calls or pending_assistant_content is not None:
            fixed_messages.append({
                "role": "assistant",
                "content": pending_assistant_content,
                **(
                    {"tool_calls": pending_tool_calls}
                    if pending_tool_calls else {}
                )
            })

        pending_tool_calls = []
        pending_assistant_content = None

    for message in source_messages:

        if not isinstance(message, dict):
            message_type = getattr(message, "type", None)

            if message_type == "function_call":
                pending_tool_calls.append({
                    "id": message.call_id,
                    "type": "function",
                    "function": {
                        "name": message.name,
                        "arguments": message.arguments or "{}"
                    }
                })

            elif message_type == "message":
                role = getattr(message, "role", "assistant")
                content = getattr(message, "content", "") or ""

                if role == "assistant":
                    if pending_assistant_content is None:
                        pending_assistant_content = content
                    else:
                        pending_assistant_content += content
                else:
                    flush_assistant()
                    fixed_messages.append({
                        "role": role,
                        "content": content
                    })

            continue

        message_type = message.get("type")

        if message_type == "function_call":
            pending_tool_calls.append({
                "id": message.get("call_id"),
                "type": "function",
                "function": {
                    "name": message.get("name"),
                    "arguments": message.get("arguments") or "{}"
                }
            })
            continue

        if message_type == "function_call_output":
            flush_assistant()
            fixed_messages.append({
                "role": "tool",
                "tool_call_id": message["call_id"],
                "content": str(message.get("output", ""))
            })
            continue

        role = message.get("role", "user")
        content = message.get("content", "")

        if role == "assistant":
            if pending_assistant_content is None:
                pending_assistant_content = content
            elif content:
                pending_assistant_content += content

            continue

        flush_assistant()

        if isinstance(content, list):
            converted = []

            for item in content:
                if not isinstance(item, dict):
                    continue

                if item.get("type") in ("input_text", "text"):
                    converted.append({
                        "type": "text",
                        "text": item.get("text", "")
                    })

                elif item.get("type") in ("input_image", "image_url"):
                    image_url = item.get("image_url")

                    if isinstance(image_url, dict):
                        image_url = image_url.get("url")

                    if image_url:
                        converted.append({
                            "type": "image_url",
                            "image_url": {"url": image_url}
                        })

            content = converted

        fixed_messages.append({
            "role": role,
            "content": content
        })

    flush_assistant()


    kwargs = {
        "model": model,
        "messages": fixed_messages,
        "max_completion_tokens": 2000
    }

    if tools:
        fixed_tools = []

        for tool in tools:
            if "function" in tool:
                fixed_tools.append(tool)
            else:
                fixed_tools.append({
                    "type": "function",
                    "function": {
                        "name": tool["name"],
                        "description": tool.get("description", ""),
                        "parameters": tool.get("parameters", {})
                    }
                })

        kwargs["tools"] = fixed_tools
        kwargs["parallel_tool_calls"] = False

    if tool_choice:
        kwargs["tool_choice"] = tool_choice

    if user:
        kwargs["user"] = user

    try:
        completion = await loop.run_in_executor(
            None,
            functools.partial(
                _ai.chat.completions.create,
                **kwargs
            )
        )

    except Exception as e:
        print("GROQ HATA TÜRÜ:", type(e).__name__, flush=True)
        print("GROQ HATA MESAJI:", str(e), flush=True)
        print("GROQ HATA KODU:", getattr(e, "status_code", None), flush=True)
        print("GROQ HATA GÖVDESİ:", getattr(e, "body", None), flush=True)

        response = getattr(e, "response", None)

        if response is not None:
            print("GROQ HTTP YANITI:", response.text, flush=True)

        raise

    response_message = completion.choices[0].message
    response_text = response_message.content or ""

    output_items = []

    if response_text:
        output_items.append(SimpleNamespace(
            type="message",
            role="assistant",
            content=response_text
        ))

    converted_tool_calls = []

    for call in (response_message.tool_calls or []):
        function_call = SimpleNamespace(
            type="function_call",
            name=call.function.name,
            arguments=call.function.arguments or "{}",
            call_id=call.id
        )

        output_items.append(function_call)
        converted_tool_calls.append(function_call)

    return SimpleNamespace(
        output_text=response_text,
        output=output_items,
        tool_calls=converted_tool_calls,
        choices=[
            SimpleNamespace(
                message=SimpleNamespace(
                    content=response_text,
                    tool_calls=getattr(response_message, "tool_calls", None)
                )
            )
        ]
    )


_embedding_model = None

def embed_text(text: str) -> list:
    global _embedding_model

    try:
        if _embedding_model is None:
            _embedding_model = TextEmbedding(
                model_name="sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
            )

        embeddings = list(_embedding_model.embed([text]))
        return embeddings[0].tolist()

    except Exception as e:
        if DEBUG:
            print(f"Yerel embedding hatası: {e}", flush=True)
        return []
def get_subreddit_posts(subreddit: str, limit: int):
    url = f"https://www.reddit.com/r/{subreddit}/top.json?t=day&limit={limit}"
    try:
        res = requests.get(url, headers=reddit_headers, timeout=10)
        res.raise_for_status()
        data = res.json()
        posts = data["data"]["children"]
        return [p["data"]["title"] for p in posts]
    except Exception:
        return []

async def analyze_image(image):
    if DEBUG:
        print(f"Analyzing image: {image}")

    response = await generate_response(
        messages=[
            {
                "role": "user",
                "content": [
                    {
                        "type": "text",
                        "text": "Describe this image in detail."
                    },
                    {
                        "type": "image_url",
                        "image_url": {
                            "url": image
                        }
                    }
                ]
            }
        ],
        model=IMAGE_MODEL,
    )

    result = response.choices[0].message.content

    if DEBUG:
        print(f"Image analysis response: {result}")

    return result

async def reddit_search(query: str, limit: int = 5):
    url = "https://www.reddit.com/search.json"
    params = {
        "q": query,
        "limit": limit,
        "sort": "relevance",
        "t": "year"
    }

    try:
        r = requests.get(url, params=params, headers=reddit_headers, timeout=10)
        r.raise_for_status()
        data = r.json()

        results = []

        for item in data["data"]["children"]:
            post = item["data"]

            title = html.unescape(post.get("title", ""))
            text = html.unescape(post.get("selftext", ""))

            combined = f"{title}\n{text}".strip()

            results.append(combined)

        return results

    except Exception:
        return []
