# Session Persistence Fix

## Problem
After logging in with Entra ID, users are redirected back to the login page instead of the chat interface. This happens because the session cookie cannot be decrypted after container restarts.

## Root Cause
The `SECRET_KEY` used to encrypt session cookies was being regenerated on every container restart using `os.urandom(24).hex()`. When the container restarts:
1. New SECRET_KEY is generated
2. Old session cookies (encrypted with old key) become unreadable
3. User appears logged out
4. Gets redirected back to login page

## Solution
Use a **persistent** SECRET_KEY that doesn't change between container restarts.

### Understanding the Keys

**SECRET_KEY (Session Secret)**
- Purpose: Encrypts session cookies
- Scope: Shared by ALL users
- Lifetime: Should persist across container restarts
- Example: `abc123def456...` (64 characters)

**Bedrock Session ID** (`session_id = f"gradio-{uuid.uuid4()[:8]}"`)
- Purpose: Tracks conversation context in Bedrock Agent
- Scope: Unique per user conversation
- Lifetime: Per conversation only
- Example: `gradio-a1b2c3d4`

**Web Session ID**
- Purpose: Identifies user's browser session
- Scope: Unique per user
- Lifetime: Until logout or expiry
- Managed automatically by SessionMiddleware

## Implementation

### 1. Terraform generates persistent SECRET_KEY
```hcl
resource "random_password" "session_secret" {
  length  = 64
  special = false
}
```

### 2. ECS task receives it as environment variable
```hcl
environment = [
  {
    name  = "SESSION_SECRET_KEY"
    value = random_password.session_secret.result
  }
]
```

### 3. App uses the persistent key
```python
SECRET_KEY = os.environ.get('SESSION_SECRET_KEY', 'dev-default-key')
app.add_middleware(SessionMiddleware, secret_key=SECRET_KEY)
```

## Deployment

```bash
cd infra/2-chatbot-interface

# Apply Terraform changes
terraform apply

# Force ECS deployment to pick up new environment variable
aws ecs update-service \
  --cluster data-platform-mcp-dev-cluster \
  --service data-platform-mcp-dev-gradio-ui-service \
  --force-new-deployment \
  --region ap-southeast-2
```

## Why This Works

1. **Terraform generates** a random 64-character key once
2. **Terraform stores** it in state file (persistent)
3. **ECS receives** the key as environment variable
4. **Container restarts** use the same key from environment
5. **Sessions persist** because cookies can still be decrypted

## Multiple Users

Q: What if 10 users access at the same time?
A: No problem! All users share the same SECRET_KEY to encrypt/decrypt their individual session cookies. Each user still gets their own unique session data.

Think of it like:
- SECRET_KEY = The lock/key system for all apartments
- Session ID = Individual apartment numbers
- Session Data = What's inside each apartment

## Debugging

Check if session is persisting:
```bash
# View logs
aws logs tail /ecs/data-platform-mcp-dev-gradio-ui --follow --region ap-southeast-2

# Look for:
# "User logged in and saved to session: {...}"
# "Session user found: {...}"
```

If you see "No user in session" after login, the SECRET_KEY likely changed.
