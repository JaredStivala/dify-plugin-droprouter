# DropRouter for Dify

[DropRouter](https://droprouter.com) is a prepaid API for models from several labs on one key. It passes each request to a third-party supplier that runs the model. This plugin adds its chat models to Dify, with a spending cap and backup models you can set on each node.

Made and maintained by DropRouter.

## Setup

1. Create a key at [droprouter.com](https://droprouter.com/#api-keys) and add funds.
2. In Dify, open **Settings > Model Provider**, choose **DropRouter** and paste the key.
3. Pick a DropRouter model in any LLM or Agent node.

Seven models are ready to pick. To use another, choose **Add Model** and enter a chat model ID from [droprouter.com/models](https://droprouter.com/models).

Saving the key checks it for free. No model runs.

## Settings on each node

| Setting | What it does |
| --- | --- |
| Cost cap (USD) | Estimates the cost before sending: your prompt plus the longest answer Max Tokens allows, at the higher of the model's two listed prices. Over the cap, the request is not sent. |
| Backup models | Model IDs separated by commas. The next one is tried if a model is unavailable (HTTP 429, 500, 502, 503, 504 or 529), cannot be reached, or is over the cap. A wrong key or low balance stops at once. |

Backups are tried only before an answer starts. The cost Dify shows uses the current listed price. Your DropRouter dashboard has the exact cost.

The prompt size in the estimate is approximate, so treat the cap as a guard, not an exact limit.

## Connection

The plugin connects only to `https://droprouter.com`. It needs outbound HTTPS and a DropRouter API key.

## Limits

Text chat and tool calls. Images, video, files and embeddings are not supported.

## Help

- Source: https://github.com/JaredStivala/dify-plugin-droprouter
- Email: support@droprouter.com
- Docs: https://droprouter.com/docs
