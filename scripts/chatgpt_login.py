"""Local sign-in commands. No model inference is performed by login/status."""
import argparse
import asyncio
import json

from backend.agent.chatgpt_auth import ChatGPTAuth
from backend.agent.llm_client import LLMError, create_llm_client, load_settings


def main(argv=None):
    parser = argparse.ArgumentParser(description="개인 ChatGPT 연결 관리")
    sub = parser.add_subparsers(dest="command", required=True)
    login = sub.add_parser("login")
    login.add_argument("--profile", default=None)
    sub.add_parser("status")
    sub.add_parser("accounts")
    sub.add_parser("models")
    args = parser.parse_args(argv)
    try:
        settings = load_settings()
        if args.command == "login" and args.profile is not None and not args.profile.strip():
            raise LLMError("CONFIG_INVALID")
        auth = ChatGPTAuth(settings)
        if args.command == "login":
            target = args.profile if args.profile is not None else settings.profile
            asyncio.run(auth.login(target))
            output = {"saved_profile": target, "active_profile": settings.profile,
                      "saved_status": auth.status(target)}
        elif args.command == "status":
            output = ({"backend": "api_key", "state": "CONFIGURED"} if settings.backend == "api_key"
                      else {"backend": settings.backend, **auth.status()})
        elif args.command == "accounts":
            output = {"active_profile": settings.profile, "accounts": auth.accounts()}
        else:
            async def models():
                async with create_llm_client(settings) as client:
                    return await client.list_models()
            output = {"backend": settings.backend, "models": asyncio.run(models())}
        print(json.dumps(output, ensure_ascii=False))
        return 0
    except LLMError as exc:
        print(json.dumps(exc.as_dict(), ensure_ascii=False))
        return 3 if exc.retryable else 2
    except KeyboardInterrupt:
        print(json.dumps({"status": "cancelled"}))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
