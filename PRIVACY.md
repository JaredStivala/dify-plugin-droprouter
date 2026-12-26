# Privacy

This plugin sends the following to `https://droprouter.com` over HTTPS when a node runs:

- the messages and tool definitions for that request
- the model ID and settings
- your DropRouter API key

DropRouter passes the request to a third-party supplier and the model's provider. DropRouter records the model, usage and cost. See [DropRouter's privacy page](https://droprouter.com/#privacy).

The plugin does not send Dify's end-user ID. It does not store or log prompts, answers or keys, and has no analytics. Dify stores the API key in its own credential store.

Questions: support@droprouter.com
