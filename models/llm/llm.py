import re
from collections.abc import Generator
from copy import deepcopy
from decimal import Decimal

import requests
from dify_plugin import OAICompatLargeLanguageModel
from dify_plugin.entities.model import AIModelEntity, I18nObject, ParameterRule, ParameterType, PriceInfo, PriceType
from dify_plugin.entities.model.llm import LLMResult
from dify_plugin.entities.model.message import PromptMessage, PromptMessageTool
from dify_plugin.errors.model import CredentialsValidateFailedError, InvokeBadRequestError, InvokeError

from models.catalog import BASE_URL, HEADERS, chat_models, check_key

PER_MILLION = Decimal("0.000001")
DEFAULT_MAX_TOKENS = 4096
# The request did not produce an answer, so a backup model may try.
RETRY_STATUS = re.compile(r"status code (429|500|502|503|504|529)\b")


class DropRouterLargeLanguageModel(OAICompatLargeLanguageModel):
    def validate_credentials(self, model: str, credentials: dict) -> None:
        check_key(credentials.get("api_key"))
        try:
            known = model in chat_models()
        except (requests.RequestException, ValueError, KeyError) as error:
            raise CredentialsValidateFailedError("Could not read DropRouter's model list. Try again.") from error
        if not known:
            raise CredentialsValidateFailedError(f"{model} is not a DropRouter chat model. See droprouter.com/models.")

    def _invoke(
        self,
        model: str,
        credentials: dict,
        prompt_messages: list[PromptMessage],
        model_parameters: dict,
        tools: list[PromptMessageTool] | None = None,
        stop: list[str] | None = None,
        stream: bool = True,
        user: str | None = None,
    ) -> LLMResult | Generator:
        parameters = dict(model_parameters)
        cap = Decimal(str(parameters.pop("max_cost_usd", None) or 0))
        backups = [name.strip() for name in str(parameters.pop("backup_models", None) or "").split(",")]
        parameters.setdefault("max_tokens", DEFAULT_MAX_TOKENS)
        candidates = list(dict.fromkeys([model, *filter(None, backups)]))
        if cap > 0:
            candidates = self._within_cap(
                candidates, credentials, prompt_messages, tools, parameters["max_tokens"], cap
            )

        for index, candidate in enumerate(candidates):
            try:
                # The end-user ID that Dify passes in `user` is not sent.
                return self._generate(
                    model=candidate,
                    credentials=self._connection(candidate, credentials),
                    prompt_messages=prompt_messages,
                    model_parameters=deepcopy(parameters),
                    tools=tools,
                    stop=stop,
                    stream=stream,
                )
            except (InvokeError, requests.ConnectTimeout) as error:
                refused = isinstance(error, requests.ConnectTimeout) or RETRY_STATUS.search(str(error))
                if not refused or index == len(candidates) - 1:
                    raise
        raise InvokeBadRequestError("No model to call.")

    def _within_cap(self, candidates, credentials, prompt_messages, tools, max_tokens, cap) -> list[str]:
        """Keep the models whose longest answer fits the cap, at the higher of their two listed prices."""
        listed = chat_models()
        fitting, costs = [], []
        for name in candidates:
            if name not in listed:
                raise InvokeBadRequestError(f"{name} is not a DropRouter chat model. See droprouter.com/models.")
            prices = [listed[name]["pricing"], listed[name].get("fallback_pricing") or {}]
            rate = {
                side: max(Decimal(str(p.get(f"{side}_per_million") or 0)) for p in prices)
                for side in ("input", "output")
            }
            tokens = self.get_num_tokens(name, self._connection(name, credentials), prompt_messages, tools)
            cost = (tokens * rate["input"] + max_tokens * rate["output"]) * PER_MILLION
            costs.append(f"{name} ${cost:.4f}")
            if cost <= cap:
                fitting.append(name)
        if not fitting:
            raise InvokeBadRequestError(
                f"Not sent. The estimated cost is over your ${cap} cap: {', '.join(costs)}. "
                "Lower Max Tokens, raise the cap or add a cheaper backup model."
            )
        return fitting

    @staticmethod
    def _connection(model: str, credentials: dict) -> dict:
        return {
            "api_key": credentials.get("api_key"),
            "endpoint_url": BASE_URL,
            "mode": "chat",
            "function_calling_type": "tool_call",
            "extra_headers": HEADERS,
        }

    def get_price(self, model: str, credentials: dict, price_type: PriceType, tokens: int) -> PriceInfo:
        """Use the current listed price, so the cost shown in Dify follows price changes."""
        try:
            pricing = chat_models()[model]["pricing"]
        except (requests.RequestException, ValueError, KeyError):
            pricing = {}
        side = "input" if price_type == PriceType.INPUT else "output"
        price = Decimal(str(pricing.get(f"{side}_per_million") or 0))
        return PriceInfo(
            unit_price=price,
            unit=PER_MILLION,
            total_amount=(tokens * price * PER_MILLION).quantize(Decimal("0.0000001")),
            currency="USD",
        )

    def get_customizable_model_schema(self, model: str, credentials: dict) -> AIModelEntity:
        row = chat_models().get(model, {})
        capabilities = row.get("capabilities") or {}
        entity = super().get_customizable_model_schema(
            model,
            {
                **self._connection(model, credentials),
                "function_calling_type": "tool_call" if capabilities.get("tools") else "no_call",
                "stream_function_calling": "supported" if capabilities.get("tools") else "not_supported",
                "context_size": str(row.get("context_length") or 32768),
                "max_tokens_to_sample": str(capabilities.get("max_output_tokens") or DEFAULT_MAX_TOKENS),
            },
        )
        for rule in entity.parameter_rules:
            if rule.name == "max_tokens":
                rule.default = min(DEFAULT_MAX_TOKENS, int(rule.max))
        entity.parameter_rules += [
            ParameterRule(
                name="max_cost_usd",
                label=I18nObject(en_us="Cost cap (USD)", zh_hans="费用上限（美元）"),
                help=I18nObject(
                    en_us="The request is not sent if its estimated cost is higher. 0 means no cap.",
                    zh_hans="预估费用高于此值时不发送请求。0 表示不限制。",
                ),
                type=ParameterType.FLOAT,
                default=0,
                min=0,
                max=100,
                precision=4,
            ),
            ParameterRule(
                name="backup_models",
                label=I18nObject(en_us="Backup models", zh_hans="备用模型"),
                help=I18nObject(
                    en_us="Model IDs separated by commas. Tried in order if the model is unavailable or over the cap.",
                    zh_hans="用逗号分隔的模型 ID。模型不可用或超出上限时依次尝试。",
                ),
                type=ParameterType.STRING,
            ),
        ]
        return entity
