import os
import subprocess

from rich.console import Console

console = Console()

_SSO_ERRORS = ("ExpiredTokenException", "UnauthorizedException", "ExpiredToken", "InvalidIdentityToken")


def _get_profile() -> str:
    return os.getenv("AWS_PROFILE", "")


def check_aws_sso() -> bool:
    """Check if AWS SSO session is valid. Returns True if authenticated."""
    try:
        result = subprocess.run(
            ["aws", "sts", "get-caller-identity", "--profile", _get_profile()],
            capture_output=True, text=True, timeout=10
        )
        return result.returncode == 0
    except (subprocess.TimeoutExpired, FileNotFoundError):
        return False


def aws_sso_login() -> bool:
    """Run aws sso login interactively. Returns True on success."""
    console.print(f"  [#f1fa8c]⚠ AWS SSO session expired.[/#f1fa8c] Logging in (profile: [#8be9fd]{_get_profile()}[/#8be9fd])...")
    console.print("  [#6272a4]This will open your browser for authentication.[/#6272a4]")
    console.print()

    try:
        result = subprocess.run(
            ["aws", "sso", "login", "--profile", _get_profile()],
            timeout=120
        )
        if result.returncode == 0:
            console.print("  [#50fa7b]✓ AWS SSO login successful.[/#50fa7b]")
            return True
        else:
            console.print("  [#ff5555]✗ AWS SSO login failed.[/#ff5555]")
            return False
    except subprocess.TimeoutExpired:
        console.print("  [#ff5555]✗ Login timed out (120s). Try again.[/#ff5555]")
        return False
    except FileNotFoundError:
        console.print("  [#ff5555]✗ 'aws' CLI not found. Install AWS CLI first.[/#ff5555]")
        return False


def ensure_aws_auth() -> bool:
    """Check AWS auth, auto-login if expired. Returns True if ready."""
    if check_aws_sso():
        return True
    return aws_sso_login()


def is_aws_expired_error(error: Exception) -> bool:
    """Check if a boto3 exception is an expired SSO token."""
    error_str = str(error)
    error_code = getattr(error, "response", {}).get("Error", {}).get("Code", "")
    return any(e in error_str or e == error_code for e in _SSO_ERRORS)


def check_code_repos() -> tuple[bool, str]:
    """Validate that GIT_REPOS_PATH points to existing directories."""
    from pathlib import Path
    paths_str = os.getenv("GIT_REPOS_PATH", "")
    if not paths_str:
        return False, "GIT_REPOS_PATH not set in .env"

    paths = [p.strip() for p in paths_str.split(",") if p.strip()]
    valid = [p for p in paths if Path(p).exists()]

    if not valid:
        return False, f"none of the {len(paths)} paths exist — check GIT_REPOS_PATH in .env"
    if len(valid) < len(paths):
        missing = [p for p in paths if not Path(p).exists()]
        return True, f"{len(valid)}/{len(paths)} repos found (missing: {', '.join(os.path.basename(p) for p in missing[:3])})"
    return True, f"{len(valid)} repos"


def check_bedrock_config() -> tuple[bool, str]:
    """Validate that Bedrock model env vars are configured (not placeholders)."""
    arn_prefix = os.getenv("BEDROCK_ARN_PREFIX", "")
    default_model = os.getenv("BEDROCK_DEFAULT_MODEL", "opus")

    if not arn_prefix:
        return False, "BEDROCK_ARN_PREFIX not set in .env"
    if "YOUR_ACCOUNT_ID" in arn_prefix:
        return False, "BEDROCK_ARN_PREFIX still has placeholder value — replace YOUR_ACCOUNT_ID with your AWS account ID"

    model_env_map = {"haiku": "BEDROCK_HAIKU_ID", "sonnet": "BEDROCK_SONNET_ID", "opus": "BEDROCK_OPUS_ID"}
    default_env_key = model_env_map.get(default_model, "BEDROCK_OPUS_ID")
    model_id = os.getenv(default_env_key, "")

    if not model_id:
        return False, f"{default_env_key} not set — needed for default model '{default_model}'"
    if "your-" in model_id or "YOUR" in model_id:
        return False, f"{default_env_key} still has placeholder value"

    return True, "configured"


def check_glean_auth() -> tuple[bool, str]:
    """Check whether the optional Glean integration is configured."""
    from .tools.loader import is_configured
    if is_configured("glean"):
        return True, "configured"
    return False, "not configured (optional)"


def check_anthropic_config() -> tuple[bool, str]:
    """Check that an Anthropic API key is available."""
    key = os.getenv("ANTHROPIC_API_KEY", "")
    if not key:
        return False, "ANTHROPIC_API_KEY not set — relying on the SDK's default credentials"
    if key.startswith("your-") or "YOUR" in key:
        return False, "ANTHROPIC_API_KEY still has placeholder value"
    return True, "configured"


def check_jira_auth() -> tuple[bool, str]:
    """Quick check that Jira credentials are configured."""
    url = os.getenv("JIRA_URL", "")
    email = os.getenv("JIRA_EMAIL", "")
    token = os.getenv("JIRA_API_TOKEN", "")
    if not all([url, email, token]):
        missing = []
        if not url:
            missing.append("JIRA_URL")
        if not email:
            missing.append("JIRA_EMAIL")
        if not token:
            missing.append("JIRA_API_TOKEN")
        return False, f"missing: {', '.join(missing)}"
    return True, "configured"


def run_health_check(verbose: bool = True) -> dict:
    """Run all auth checks at startup. Returns status dict."""
    results = {}

    if verbose:
        console.print("  [#6272a4]Running auth checks...[/#6272a4]")

    from .llm import get_provider
    provider = get_provider()
    results["provider"] = provider

    if provider == "bedrock":
        aws_ok = check_aws_sso()
        if not aws_ok:
            aws_ok = aws_sso_login()
        results["aws"] = aws_ok
        results["llm"] = aws_ok
        if verbose:
            status = "[#50fa7b]✓[/#50fa7b]" if aws_ok else "[#ff5555]✗[/#ff5555]"
            console.print(f"  {status} AWS Bedrock (SSO)")
    else:
        key_ok, key_msg = check_anthropic_config()
        # A missing key is not fatal: the SDK may find other credentials.
        # The connection test that follows decides.
        results["llm"] = True
        if verbose:
            status = "[#50fa7b]✓[/#50fa7b]" if key_ok else "[#f1fa8c]○[/#f1fa8c]"
            extra = "" if key_ok else f" — {key_msg}"
            console.print(f"  {status} Anthropic API{extra}")

    # Jira
    jira_ok, jira_msg = check_jira_auth()
    results["jira"] = jira_ok
    if verbose:
        status = "[#50fa7b]✓[/#50fa7b]" if jira_ok else "[#ff5555]✗[/#ff5555]"
        extra = "" if jira_ok else f" — {jira_msg}"
        console.print(f"  {status} Jira{extra}")

    # Bedrock model config
    if provider == "bedrock":
        bedrock_ok, bedrock_msg = check_bedrock_config()
        results["bedrock_config"] = bedrock_ok
        if verbose:
            status = "[#50fa7b]✓[/#50fa7b]" if bedrock_ok else "[#ff5555]✗[/#ff5555]"
            extra = "" if bedrock_ok else f" — {bedrock_msg}"
            console.print(f"  {status} Bedrock models{extra}")

    # Code repos
    repos_ok, repos_msg = check_code_repos()
    results["repos"] = repos_ok
    if verbose:
        status = "[#50fa7b]✓[/#50fa7b]" if repos_ok else "[#ff5555]✗[/#ff5555]"
        extra = "" if repos_ok else f" — {repos_msg}"
        console.print(f"  {status} Code repos{extra}")

    # Project context file (optional, but strongly recommended)
    from .prompts import resolve_project_context_path
    context_path = os.getenv("PROJECT_CONTEXT_FILE", "").strip()
    context_ok = resolve_project_context_path(context_path) is not None
    results["project_context"] = context_ok
    if verbose:
        if context_ok:
            console.print("  [#50fa7b]✓[/#50fa7b] Project context")
        elif context_path:
            console.print(f"  [#ff5555]✗[/#ff5555] Project context — file not found: {context_path}")
        else:
            console.print("  [#6272a4]○[/#6272a4] Project context — PROJECT_CONTEXT_FILE not set (optional)")

    # Optional integrations (non-blocking)
    from .tools.loader import OPTIONAL_TOOL_GROUPS, is_configured
    for group in OPTIONAL_TOOL_GROUPS:
        ok = is_configured(group)
        results[group] = ok
        if verbose:
            status = "[#50fa7b]✓[/#50fa7b]" if ok else "[#6272a4]○[/#6272a4]"
            extra = "" if ok else " — not configured (optional)"
            console.print(f"  {status} {group.capitalize()}{extra}")

    if verbose:
        console.print()

    return results
