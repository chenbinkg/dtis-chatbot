# Debug Session Issues

## Test Endpoints

After deploying, test these endpoints:

### 1. Test basic session functionality
```bash
curl -c cookies.txt https://data-platform-mcp-dev-alb-502822202.ap-southeast-2.elb.amazonaws.com/test-session
curl -b cookies.txt https://data-platform-mcp-dev-alb-502822202.ap-southeast-2.elb.amazonaws.com/test-session
```
Should return same session data on second call.

### 2. Check session after login
After logging in via browser, check:
```bash
# In browser console, copy the session cookie value, then:
curl -H "Cookie: session=YOUR_SESSION_COOKIE" \
  https://data-platform-mcp-dev-alb-502822202.ap-southeast-2.elb.amazonaws.com/debug-session
```

## Check CloudWatch Logs

```bash
aws logs tail /ecs/data-platform-mcp-dev-gradio-ui --follow --region ap-southeast-2 --filter-pattern "callback\|session\|user"
```

Look for:
1. `"Login endpoint hit, session before: {...}"`
2. `"Callback received with query params: ..."`
3. `"Token received: ..."`
4. `"User logged in and saved to session: ..."`
5. `"Session user found: ..."`

## Common Issues

### Issue 1: Session cookie not being set
**Symptom:** `/debug-session` shows empty session after login
**Cause:** Cookie domain/path mismatch or HTTPS issues
**Fix:** Check `same_site` and `secure` settings in SessionMiddleware

### Issue 2: PKCE code_verifier not found
**Symptom:** OAuth error: "code_verifier not found in session"
**Cause:** Session not persisting between `/login` and `/callback`
**Fix:** Ensure SECRET_KEY is consistent

### Issue 3: Session works but redirect fails
**Symptom:** Session has user data but still redirects to login
**Cause:** `get_user()` function not reading session correctly
**Fix:** Check session key name matches

## Manual Test Flow

1. Visit `/login-page` - should show login button
2. Click "Login with Entra ID" - redirects to Cognito
3. Login with Entra ID - redirects to `/callback?code=...`
4. Check logs for "User logged in and saved to session"
5. Should redirect to `/gradio`
6. Visit `/debug-session` - should show user data

## If Still Failing

Check if the issue is:
- **Session not saving**: Add `request.session.modified = True` after setting user
- **Cookie not sent**: Check browser dev tools → Network → Cookies
- **ALB stripping cookies**: Check ALB stickiness settings
