# Entra IDP Authentication Setup Guide

## Overview

Your setup uses **SAML federation** with Entra ID via Cognito. Since SAML uses public client flow, **no client secret is required**. The app uses PKCE (Proof Key for Code Exchange) for secure authentication.

## Step 1: Generate Session Secret Key (Optional)

```bash
export SECRET_KEY=$(python -c "import secrets; print(secrets.token_hex(32))")
```

Or let the app generate one automatically (will change on restart).

## Step 2: Install Dependencies

```bash
cd src/gradio_ui
pip install -r requirements.txt
```

## Step 3: Run the Application

```bash
python app.py
```

## How It Works (SAML + PKCE Flow)

1. User visits `/` → redirected to `/login-page`
2. User clicks "Login with Entra ID" → redirected to `/login`
3. App generates PKCE code challenge and redirects to Cognito
4. Cognito shows "Continue with EntraIDP" button
5. User authenticates with Entra ID (SAML)
6. Cognito redirects back to `/callback?code=AUTHORIZATION_CODE`
7. App exchanges authorization code + PKCE verifier for access token (no secret needed)
8. App fetches user info and stores in session
9. User redirected to `/gradio` (protected chat interface)

## Cognito App Client Configuration

Ensure your app client is configured as:
- **Authentication flows**: Authorization code grant
- **OAuth 2.0 grant types**: Authorization code
- **OpenID Connect scopes**: email, openid
- **Callback URLs**: `https://data-platform-mcp-dev-alb-502822202.ap-southeast-2.elb.amazonaws.com/callback`
- **Identity providers**: EntraIDP (SAML)
- **Client secret**: Not required (public client)

## Troubleshooting

- **"Not Found" on callback**: Ensure callback URL matches exactly in Cognito settings
- **OAuth error**: Check PKCE is enabled and identity provider is linked
- **Session not persisting**: Set SECRET_KEY environment variable
- **Empty callback page**: Check FastAPI routes are registered before Gradio mount
