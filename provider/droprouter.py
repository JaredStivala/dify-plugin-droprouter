from dify_plugin import ModelProvider

from models.catalog import check_key


class DropRouterProvider(ModelProvider):
    def validate_provider_credentials(self, credentials: dict) -> None:
        check_key(credentials.get("api_key"))
