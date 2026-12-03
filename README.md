
# 🎀 HANA CHAN

Hana Chan is a Discord AI companion powered by Google Gemini.

## Features

- Natural Indonesian conversations
- Sweet and friendly personality
- Emotional and expressive conversational style
- Smart responses and problem solving
- Friendly conversations and storytelling
- Romantic jokes and playful interactions
- Per-user conversation history
- Automatic Gemini Flash model discovery
- Discord message splitting
- Error handling and timeout protection

## Requirements

- Python 3.10+
- Discord Bot Token
- Google Gemini API Key

## Installation

Install dependencies:

```bash
pip install -r requirements.txt
```

## Environment Variables

Configure these variables in your hosting panel:

```env
DISCORD_TOKEN=your_discord_token
GEMINI_KEY=your_gemini_api_key
CHANNEL_ID=1576502597320441958
GEMINI_MODEL=gemini-2.5-flash
```

## Run

```bash
python main.py
```

## Discord Configuration

Enable Message Content Intent in the Discord Developer Portal.

Make sure the bot has permission to:

- View Channels
- Send Messages
- Read Message History

## Security

Never upload real Discord tokens or Gemini API keys to GitHub.

Keep credentials inside your hosting environment variables.

## Project

Name: HANA CHAN

Platform: Discord

AI Provider: Google Gemini
