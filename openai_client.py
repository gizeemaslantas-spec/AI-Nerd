import os
import asyncio
import functools
import requests
import html
from openai import OpenAI
from openrouter import OpenRouter
from config import MODEL, DEBUG, EMBED_MODEL, IMAGE_MODEL
from credentials import ai_key
gemini_key = os.getenv("GEMINI_API_KEY")

_gemini = OpenAI(
    api_key=gemini_key,
    base_url="https://generativelanguage.googleapis.com/v1beta/openai/"
)

_ai = OpenAI(api_key=ai_key, base_url="https://api.groq.com/openai/v1")

reddit_headers = {
    "User-Agent": "AI-Nerd/2.0 (Nerdlabs AI)"
}


async def generate_response(messages, tools=None, tool_choice=None, model=MODEL, channel_id=None, instructions=None, effort=None, user=None):
    loop = asyncio.get_event_loop()

    if DEBUG:
        print(f"Instructions: {instructions}. Generating response with model: {model} and channel id: {channel_id}.")

    if instructions:
        messages = [{"role": "developer", "content": instructions}] + messages

    # Gemini için mesaj biçimini düzenle
    fixed_messages = []

    for message in messages:
        message = dict(message)
        content = message.get("content")

        if isinstance(content, list):
            fixed_content = []
            for item in content:
                if item.get("type") == "input_text":
                    fixed_content.append({
                        "type": "text",
                        "text": item.get("text", "")
                    })
                elif item.get("type") == "input_image":
                    fixed_content.append({
                        "type": "image_url",
                        "image_url": {
                            "url": item.get("image_url")
                        }
                    })
                else:
                    fixed_content.append(item)

            message["content"] = fixed_content

        fixed_messages.append(message)

    kwargs = {
        "model": model,
        "messages": fixed_messages,
        "max_tokens": 2000
    }

    if tools:
        fixed_tools = []

        for tool in tools:
            if "function" not in tool:
                fixed_tools.append({
                    "type": "function",
                    "function": {
                        "name": tool["name"],
                        "description": tool.get("description", ""),
                        "parameters": tool.get("parameters", {})
                    }
                })
            else:
                fixed_tools.append(tool)

        kwargs["tools"] = fixed_tools

    if tool_choice:
        kwargs["tool_choice"] = tool_choice

    if user:
        kwargs["user"] = user

    completion = await loop.run_in_executor(
        None,
        functools.partial(
            _gemini.chat.completions.create,
            **kwargs
        )
    )

    return completion

def embed_text(text: str) -> list:
    if DEBUG:
        print(f"""Embedding text "{text}" with model: {EMBED_MODEL}""")

    try:
        with OpenRouter(api_key=ai_key, timeout_ms=10000) as open_router: # Added timeout because this little shit kept freezing up my bot
            res = open_router.embeddings.generate(input=text, model=EMBED_MODEL)
            return res.data[0].embedding
    except Exception as e:
        if DEBUG:
            print(f"embed_text failed: {e}")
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
                        "type": "input_text",
                        "text": "Describe this image in detail."
                    },
                    {
                        "type": "input_image",
                        "image_url": image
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

            results.append({combined})

        return results

    except Exception:
        return []
