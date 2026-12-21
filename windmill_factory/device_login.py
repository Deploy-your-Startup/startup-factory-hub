"""One long-lived native Windmill job owns the Codex device-code exchange."""

from urllib.parse import urlsplit
import time

from windmill_factory import browser_login as login, codex_client, core


def wait(attempt_id):
    client = None
    try:
        with core.LOCK:
            attempt = login.require(attempt_id)
            if attempt["status"] != "starting":
                return {"status": attempt["status"]}
        if attempt.get("provider") == "claude":
            from windmill_factory import claude_login
            return claude_login.wait(attempt)
        client = codex_client.Client(attempt["account_id"])
        result = client.request("account/login/start", {"type": "chatgptDeviceCode"})
        url = urlsplit(result["verificationUrl"])
        if (
            (url.scheme, url.netloc, url.path) != ("https", "auth.openai.com", "/codex/device")
            or url.query
            or url.fragment
            or not result.get("userCode")
            or not result.get("loginId")
        ):
            raise ValueError("Codex returned an invalid sign-in page.")
        with core.LOCK:
            attempt = login.require(attempt_id)
            if attempt["status"] != "starting":
                return {"status": attempt["status"]}
            attempt.update(
                status="waiting", authorization_url=result["verificationUrl"], user_code=result["userCode"]
            )
            core.put("logins", attempt_id, attempt)
        while time.time() < attempt["expires_at"]:
            event = client.event(max(1, attempt["expires_at"] - time.time()))
            if "id" in event and "method" in event:
                client.reject(event)
                continue
            params = event.get("params", {})
            if event.get("method") != "account/login/completed" or params.get("loginId") != result["loginId"]:
                continue
            if not params.get("success"):
                raise ValueError(
                    "OpenAI sign-in not completed. Please check the device code sign-in in ChatGPT."
                )
            account = codex_client.require_account(client)
            with core.LOCK:
                attempt = login.require(attempt_id)
                if attempt["status"] != "waiting":
                    return {"status": attempt["status"]}
                email = account.get("email", "")
                if attempt["previous_account_id"]:
                    old = login.read(attempt["previous_account_id"])
                    if old.get("email") and old["email"] != email:
                        raise ValueError("Please sign in with the ChatGPT account that was originally connected.")
                login.write(attempt["account_id"], {"auth_type": "codex", "email": email})
                attempt.update(status="authorized", email=email)
                core.put("logins", attempt_id, attempt)
            return {"status": "authorized"}
        raise ValueError("The sign-in has expired. Please start again.")
    except Exception as error:
        with core.LOCK:
            attempt = core.get("logins", attempt_id)
            if attempt and attempt["status"] in {"starting", "waiting", "verifying"}:
                attempt.pop("ciphertext", None)
                attempt.pop("authorization_url", None)
                attempt.update(
                    status="failed",
                    error=str(error)
                    if isinstance(error, ValueError)
                    else "Sign-in failed. Please start again.",
                )
                core.put("logins", attempt_id, attempt)
        raise
    finally:
        if client:
            client.close()
