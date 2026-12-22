import os

token = os.getenv("AI_NERD_DISCORD_TOKEN")
ai_key = os.getenv("AI_NERD_AI_KEY")
openrouter_key = os.getenv("OPENROUTER_API_KEY")

print("GROQ ANAHTARI VAR MI:", bool(ai_key))
print("OPENROUTER ANAHTARI VAR MI:", bool(openrouter_key))

MEMORY_KEY_B64 = os.getenv("AI_NERD_MEMORY_KEY_B64")
