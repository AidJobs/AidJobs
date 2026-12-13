import os


class Capabilities:
    @staticmethod
    def is_search_enabled() -> bool:
        enabled = os.getenv("AIDJOBS_ENABLE_SEARCH", "true").lower() == "true"
        if not enabled:
            return False
        
        # Check for both new and legacy env var formats
        has_new_config = bool(
            os.getenv("MEILISEARCH_URL") and os.getenv("MEILISEARCH_KEY")
        )
        has_legacy_config = bool(
            os.getenv("MEILI_HOST") and (
                os.getenv("MEILI_MASTER_KEY") or os.getenv("MEILI_API_KEY")
            )
        )
        
        return has_new_config or has_legacy_config

    @staticmethod
    def is_ai_enabled() -> bool:
        return bool(os.getenv("OPENROUTER_API_KEY"))

    @staticmethod
    def is_payments_enabled() -> bool:
        enabled = os.getenv("AIDJOBS_ENABLE_PAYMENTS", "false").lower() == "true"
        provider = os.getenv("PAYMENT_PROVIDER", "auto")
        
        if provider == "paypal":
            has_config = bool(
                os.getenv("PAYPAL_CLIENT_ID") and os.getenv("PAYPAL_CLIENT_SECRET")
            )
        elif provider == "razorpay":
            has_config = bool(
                os.getenv("RAZORPAY_KEY_ID") and os.getenv("RAZORPAY_KEY_SECRET")
            )
        elif provider == "auto":
            has_config = bool(
                (os.getenv("PAYPAL_CLIENT_ID") and os.getenv("PAYPAL_CLIENT_SECRET"))
                or (os.getenv("RAZORPAY_KEY_ID") and os.getenv("RAZORPAY_KEY_SECRET"))
            )
        else:
            has_config = False
        
        return enabled and has_config

    @staticmethod
    def is_cv_enabled() -> bool:
        enabled = os.getenv("AIDJOBS_ENABLE_CV", "false").lower() == "true"
        has_config = bool(
            os.getenv("CV_MAX_FILE_MB") and os.getenv("CV_TRANSIENT_HOURS")
        )
        return enabled and has_config

    @staticmethod
    def is_findearn_enabled() -> bool:
        enabled = os.getenv("AIDJOBS_ENABLE_FINDEARN", "true").lower() == "true"
        return enabled

    @classmethod
    def get_capabilities(cls) -> dict:
        return {
            "search": cls.is_search_enabled(),
            "cv": False,
            "payments": False,
            "findearn": False,
        }
