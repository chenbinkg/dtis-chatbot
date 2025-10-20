# Final Fix: Session Not Persisting After Login

## Root Cause
**ALB was not configured with stickiness**, causing requests to be distributed across multiple ECS tasks. Sessions are stored in-memory per task, so:

1. User logs in → Request goes to Task A → Session saved in Task A
2. User redirected to `/` → Request goes to Task B → No session found
3. User redirected back to login page

## The Fix

### 1. Enable ALB Stickiness (CRITICAL)
```hcl
resource "aws_lb_target_group" "gradio_ui" {
  # ... existing config ...
  
  stickiness {
    type            = "lb_cookie"
    cookie_duration = 3600
    enabled         = true
  }
}
```

### 2. Use Persistent SECRET_KEY
```hcl
resource "random_password" "session_secret" {
  length  = 64
  special = false
}

# In ECS task definition
environment = [
  {
    name  = "SESSION_SECRET_KEY"
    value = random_password.session_secret.result
  }
]
```

### 3. Improved Error Handling in Callback
- Added logging at each step
- Direct redirect to `/gradio` after successful login
- Better error messages

## Deploy

```bash
cd infra/2-chatbot-interface

# Apply changes
terraform apply

# Force new deployment
aws ecs update-service \
  --cluster data-platform-mcp-dev-cluster \
  --service data-platform-mcp-dev-gradio-ui-service \
  --force-new-deployment \
  --region ap-southeast-2
```

## Why Stickiness is Critical

Without stickiness:
```
Login Request  → Task 1 (session saved)
Redirect to /  → Task 2 (no session) → Back to login
```

With stickiness:
```
Login Request  → Task 1 (session saved)
Redirect to /  → Task 1 (session found) → Go to chat
All requests   → Task 1 (same task)
```

## Verify

After deployment:

1. **Test stickiness:**
```bash
# First request
curl -c cookies.txt https://your-alb.amazonaws.com/test-session

# Second request (should return same session)
curl -b cookies.txt https://your-alb.amazonaws.com/test-session
```

2. **Test login flow:**
- Visit `/login-page`
- Click "Login with Entra ID"
- Complete authentication
- Should land on `/gradio` chat page

3. **Check logs:**
```bash
aws logs tail /ecs/data-platform-mcp-dev-gradio-ui --follow --region ap-southeast-2
```

Look for:
- `"User logged in and saved to session: {...}"`
- `"Redirecting to /gradio for user: ..."`

## Alternative: Use Redis for Sessions (Future Enhancement)

For production with multiple tasks, consider using Redis for session storage:

```python
from starlette_session import SessionMiddleware
from starlette_session.backends import BackendType

app.add_middleware(
    SessionMiddleware,
    secret_key=SECRET_KEY,
    backend_type=BackendType.redis,
    backend_config={'url': 'redis://your-redis:6379'}
)
```

This allows sessions to work across all tasks without stickiness.
