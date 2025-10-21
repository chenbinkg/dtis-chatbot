import os
import json
import boto3
import gradio as gr
import requests
import base64
import uuid
from fastapi import FastAPI, Request, Depends, APIRouter
from authlib.integrations.starlette_client import OAuth
from starlette.config import Config
from starlette.responses import RedirectResponse, JSONResponse
from starlette.middleware.sessions import SessionMiddleware

# Function to get parameters from SSM
def get_ssm_parameter(name, default_value=None):
    try:
        ssm_client = boto3.client('ssm', region_name=os.environ.get('AWS_REGION', 'ap-southeast-2'))
        response = ssm_client.get_parameter(Name=name, WithDecryption=True)
        return response['Parameter']['Value']
    except Exception as e:
        print(f"Error getting SSM parameter {name}: {str(e)}")
        return default_value

# Get configuration from SSM Parameter Store
AWS_REGION = get_ssm_parameter('/remote-mcp-server/aws-region', 'ap-southeast-2')
MCP_SERVER_URL = get_ssm_parameter('/remote-mcp-server/mcp-server-url', 'http://localhost:8000')
MONGODB_MCP_SERVER_URL = get_ssm_parameter('/remote-mcp-server/mongodb-mcp-server-url', 'http://localhost:8001')
COGNITO_USER_POOL_ID = get_ssm_parameter('/remote-mcp-server/cognito-user-pool-id')
COGNITO_CLIENT_ID = get_ssm_parameter('/remote-mcp-server/cognito-client-id')
COGNITO_DOMAIN = get_ssm_parameter('/remote-mcp-server/cognito-domain', 'https://data-platform-mcp-dev-auth.auth.ap-southeast-2.amazoncognito.com')
REDIRECT_URI = get_ssm_parameter('/remote-mcp-server/redirect-uri', 'https://data-platform-mcp-dev-alb-502822202.ap-southeast-2.elb.amazonaws.com/callback')
BEDROCK_AGENT_ID = get_ssm_parameter('/remote-mcp-server/bedrock-agent-id')
BEDROCK_AGENT_ALIAS_ID = get_ssm_parameter('/remote-mcp-server/bedrock-agent-alias-id')
# Use environment variable for session secret, fallback to a fixed default for dev
SECRET_KEY = os.environ.get('SESSION_SECRET_KEY', 'dev-secret-key-change-in-production-' + os.environ.get('AWS_REGION', 'default'))
if SECRET_KEY.startswith('dev-secret'):
    print("WARNING: Using default session secret. Set SESSION_SECRET_KEY environment variable in production.")

# Initialize Bedrock client
bedrock_runtime = boto3.client(
    service_name="bedrock-runtime",
    region_name=AWS_REGION
)

# Initialize Bedrock agent client
bedrock_agent = boto3.client(
    service_name="bedrock-agent-runtime",
    region_name=AWS_REGION
)

# Initialize FastAPI app
app = FastAPI()

# Add health check endpoint BEFORE middleware to ensure it's not affected
@app.get('/health')
async def health_check():
    return {"status": "healthy"}

@app.get('/debug-session')
async def debug_session(request: Request):
    return {
        "session_data": dict(request.session),
        "has_user": 'user' in request.session,
        "user_data": request.session.get('user', 'No user'),
        "cookies": dict(request.cookies)
    }

@app.get('/test-session')
async def test_session(request: Request):
    # Test setting and reading session
    request.session['test'] = 'value'
    return {"test": request.session.get('test'), "all": dict(request.session)}

app.add_middleware(SessionMiddleware, secret_key=SECRET_KEY, max_age=3600, same_site='lax')

# Configure OAuth (public client - no secret needed for SAML)
config_data = {'COGNITO_CLIENT_ID': COGNITO_CLIENT_ID}
starlette_config = Config(environ=config_data)
oauth = OAuth(starlette_config)
oauth.register(
    name='cognito',
    client_id=COGNITO_CLIENT_ID,
    client_secret=None,
    authorize_url=f'{COGNITO_DOMAIN}/oauth2/authorize',
    access_token_url=f'{COGNITO_DOMAIN}/oauth2/token',
    userinfo_endpoint=f'{COGNITO_DOMAIN}/oauth2/userInfo',
    jwks_uri=f'https://cognito-idp.{AWS_REGION}.amazonaws.com/{COGNITO_USER_POOL_ID}/.well-known/jwks.json',
    client_kwargs={'scope': 'email openid', 'code_challenge_method': 'S256'}
)

def get_user(request: Request):
    user = request.session.get('user')
    if user:
        print(f"Session user found: {user}")
        return user.get('email')
    print("No user in session")
    return None

@app.get('/login')
async def login(request: Request):
    print(f"Login endpoint hit, session before: {dict(request.session)}")
    redirect_uri = REDIRECT_URI
    print(f"Redirecting to Cognito with redirect_uri: {redirect_uri}")
    response = await oauth.cognito.authorize_redirect(request, redirect_uri)
    print(f"Session after authorize_redirect: {dict(request.session)}")
    return response

@app.get('/callback')
async def callback(request: Request):
    try:
        print(f"Callback received with query params: {request.query_params}")
        print(f"Callback URL: {request.url}")
        
        # Check if we have the authorization code
        if 'code' not in request.query_params:
            print("ERROR: No authorization code in callback")
            return RedirectResponse(url='/login-page')
        
        # For public client with PKCE
        token = await oauth.cognito.authorize_access_token(request)
        print(f"Token received: {token.keys() if token else 'None'}")
        
        if not token:
            print("ERROR: No token received from Cognito")
            return RedirectResponse(url='/login-page')
        
        userinfo = token.get('userinfo', {})
        
        # If userinfo not in token, fetch it
        if not userinfo and 'access_token' in token:
            print("Fetching userinfo from endpoint")
            resp = await oauth.cognito.get(f'{COGNITO_DOMAIN}/oauth2/userInfo', token=token)
            userinfo = resp.json()
        
        if not userinfo:
            print("ERROR: No userinfo received")
            return RedirectResponse(url='/login-page')
        
        request.session['user'] = userinfo
        print(f"User logged in and saved to session: {userinfo}")
        print(f"Session contents: {dict(request.session)}")
        
        # Redirect directly to /gradio instead of /
        return RedirectResponse(url='/gradio')
    except Exception as e:
        print(f"OAuth error: {e}")
        import traceback
        traceback.print_exc()
        return RedirectResponse(url='/login-page')

@app.get('/logout')
async def logout(request: Request):
    request.session.pop('user', None)
    return RedirectResponse(url='/')

# Login page
with gr.Blocks() as login_demo:
    gr.Markdown("# Data Platform Chatbot")
    gr.Markdown("Please login to continue")
    gr.Button("Login with Entra ID", link="/login")

app = gr.mount_gradio_app(app, login_demo, path="/login-page")

# Root endpoint - defined after Gradio mount to avoid conflicts
@app.get('/')
async def public(request: Request, user: str = Depends(get_user)):
    print(f"Root endpoint hit, user: {user}")
    if user:
        print(f"Redirecting to /gradio for user: {user}")
        return RedirectResponse(url='/gradio')
    print("No user, redirecting to /login-page")
    return RedirectResponse(url='/login-page')

# Main chat interface
with gr.Blocks(title="Data Platform Chatbot") as demo:
    gr.Markdown("# Data Platform Chatbot")
    gr.Markdown("Connect with MongoDB through our MCP server")
    gr.Markdown("Disclaimer: Please note that chatbot responses may not always be accurate or reliable. Always verify critical information independently.")
    gr.Button("Logout", link="/logout")
    
    with gr.Tab("Chat"):
        chatbot = gr.Chatbot(type="messages", height=600)
        msg = gr.Textbox(label="Message")
        
        with gr.Row():
            verbose_mode = gr.Checkbox(label="Show Reasoning", value=False)
            clear = gr.Button("Clear")
        
        # File download section
        with gr.Row(visible=False) as download_row:
            download_file = gr.File(label="Download Generated File", visible=False)
            download_info = gr.Textbox(label="File Info", visible=False)
        
        # Map display section  
        map_html = gr.HTML(visible=False)
        
        def respond(message, chat_history, verbose, request: gr.Request):
            if not request.username:
                yield chat_history + [{"role": "assistant", "content": "Please login first"}], ""
                return
            
            # Add user message to history
            chat_history.append({"role": "user", "content": message})
            
            # Initialize assistant message
            chat_history.append({"role": "assistant", "content": ""})
            
            # Get response from MCP server via Bedrock agent
            try:
                print(f"Invoking Bedrock Agent - ID: {BEDROCK_AGENT_ID}, Alias: {BEDROCK_AGENT_ALIAS_ID}")
                print(f"Message: {message}, Show Reasoning: {verbose}")
                # enhanced_message = message
                
                # Bedrock agent session ID - unique per conversation
                session_id = f"gradio-{str(uuid.uuid4())[:8]}"
                # Limit conversation context to prevent token overflow
                MAX_CONTEXT_CHARS = 50000  # ~12,500 tokens
                context = ""
                
                if len(chat_history) > 1:
                    # Only include recent messages that fit within limit
                    recent_messages = []
                    char_count = len(message)
                    
                    for msg in reversed(chat_history[:-1]):
                        msg_text = f"{msg['role']}: {msg['content']}\n"
                        if char_count + len(msg_text) > MAX_CONTEXT_CHARS:
                            break
                        recent_messages.insert(0, msg_text)
                        char_count += len(msg_text)
                    
                    if recent_messages:
                        context = "Recent conversation:\n" + "".join(recent_messages) + "\nCurrent question: "
                
                enhanced_message = context + message
                
                # Final safety check
                if len(enhanced_message) > 100000:  # ~25,000 tokens
                    enhanced_message = message  # Fall back to just current message

                
                # Use invoke_agent_with_response_stream for true streaming
                response = bedrock_agent.invoke_agent(
                    agentId=BEDROCK_AGENT_ID,
                    agentAliasId=BEDROCK_AGENT_ALIAS_ID,
                    inputText=enhanced_message,
                    sessionId=session_id,
                    enableTrace=True,
                    streamingConfigurations={
                        'streamFinalResponse': True
                    }
                )
                # TO-DO: when the chat history is too long, then ask agent to summarize the session
                print(f"Bedrock agent response keys: {list(response.keys())}")
                
                # Extract response text from Bedrock agent response
                # Bedrock agent returns streaming response, need to read it properly
                result_text = ""
                reasoning_steps = []
                print(f"Full Bedrock response: {response}")
                
                if 'completion' in response:
                    event_stream = response['completion']
                    try:
                        for event in event_stream:
                            print(f"Processing event: {event}")
                            if 'chunk' in event:
                                chunk = event['chunk']
                                if 'bytes' in chunk:
                                    chunk_text = chunk['bytes'].decode('utf-8')
                                    # print(f"Chunk text: {chunk_text}")
                                    result_text += chunk_text
                                    
                                    # Update chat history with streaming response (prepend reasoning if exists)
                                    full_content = "".join(reasoning_steps) + result_text
                                    chat_history[-1]["content"] = full_content
                                    yield chat_history, ""
                                    
                                    # Add delay to slow down word appearance
                                    import time
                                    time.sleep(0.05)  # 50ms delay between chunks
                            elif 'trace' in event:
                                # Check if this trace contains the final response
                                trace_outer = event.get('trace', {})
                                trace_inner = trace_outer.get('trace', {})
                                orchestration_trace = trace_inner.get('orchestrationTrace', {})
                                
                                # Capture reasoning steps for verbose mode and display immediately
                                if verbose and 'modelInvocationOutput' in orchestration_trace:
                                    model_output = orchestration_trace['modelInvocationOutput']
                                    if 'rawResponse' in model_output and 'content' in model_output['rawResponse']:
                                        content_json = json.loads(model_output['rawResponse']['content'])
                                        content_array = content_json.get("content", [])
                                        # Extract thinking content from the content array
                                        import re
                                        if content_array:
                                            for content_item in content_array:
                                                if 'text' in content_item:
                                                    text_content = content_item.get("text", "")
                                                    if text_content:
                                                        if '</thinking>' in text_content:
                                                            thinking_match = re.search(r'<thinking>(.*?)</thinking>', text_content, re.DOTALL)
                                                            if thinking_match:
                                                                thinking_text = thinking_match.group(1).strip()
                                                                reasoning_step = f"🤔 **Agent Thinking**: {thinking_text}\n\n"
                                                                reasoning_steps.append(reasoning_step)
                                                                # Display reasoning immediately
                                                                chat_history[-1]["content"] = "".join(reasoning_steps) + result_text
                                                                yield chat_history, ""
                                                        if '</answer>' in text_content:
                                                            answer_match = re.search(r'<answer>(.*?)</answer>', text_content, re.DOTALL)
                                                            if answer_match:
                                                                answer_text = answer_match.group(1).strip()
                                                                reasoning_step = f"💡 **Agent Answer Preview**: {answer_text[:100]}...\n\n"
                                                                reasoning_steps.append(reasoning_step)
                                                                # Display reasoning immediately
                                                                chat_history[-1]["content"] = "".join(reasoning_steps) + result_text
                                                                yield chat_history, ""

                                
                                # Capture tool results for verbose mode and display immediately
                                if verbose and 'observation' in orchestration_trace:
                                    observation = orchestration_trace['observation']
                                    if 'actionGroupInvocationOutput' in observation:
                                        action_output = observation['actionGroupInvocationOutput']
                                        if 'text' in action_output:
                                            try:
                                                tool_result = json.loads(action_output['text'])
                                                print("Tool result:", tool_result)
                                                if tool_result.get('status') == 'success':
                                                    result_data = tool_result.get('result', {})
                                                    tool_step = f"✅ **Tool Result**: {str(result_data)[:200]}...\n\n"
                                                    reasoning_steps.append(tool_step)
                                                else:
                                                    tool_step = f"❌ **Tool Error**: {tool_result.get('message', 'Unknown error')}\n\n"
                                                    reasoning_steps.append(tool_step)
                                            except:
                                                tool_step = f"📄 **Tool Output**: {action_output['text'][:200]}...\n\n"
                                                reasoning_steps.append(tool_step)
                                            
                                            # Display tool result immediately
                                            chat_history[-1]["content"] = "".join(reasoning_steps) + result_text
                                            yield chat_history, ""
                                
                                # print(f"Trace event: {trace}")  # Comment out to reduce log noise
                    except Exception as stream_error:
                        print(f"Error processing stream: {stream_error}")
                        result_text = f"Stream processing error: {str(stream_error)}"
                    
                    # Reasoning steps are already displayed in real-time, just finalize
                    result = "".join(reasoning_steps) + result_text if result_text else "No response from agent"
                else:
                    result = "No completion in response"
                
                print(f"Final result: {result}")
                
                # Update final response
                chat_history[-1]["content"] = result
                
                # Parse result if it's JSON string containing file/map data
                try:
                    if isinstance(result, str) and ('{' in result and '}' in result):
                        # Try to extract JSON from result text
                        import re
                        json_match = re.search(r'\{.*\}', result, re.DOTALL)
                        if json_match:
                            result_data = json.loads(json_match.group())
                            
                            if 'file_data' in result_data:
                                # Handle file download
                                import tempfile
                                import os
                                
                                file_data = base64.b64decode(result_data['file_data'])
                                temp_file = tempfile.NamedTemporaryFile(delete=False, suffix=f".{result_data['format']}")
                                temp_file.write(file_data)
                                temp_file.close()
                                
                                download_file.update(value=temp_file.name, visible=True)
                                download_info.update(value=f"Generated {result_data['filename']} with {result_data['rows']} rows", visible=True)
                                download_row.update(visible=True)
                                
                                chat_history[-1]["content"] = f"✅ Generated {result_data['filename']} with {result_data['rows']} rows. Download available below."
                            
                            elif 'map_html' in result_data:
                                # Handle map display
                                map_html.update(value=result_data['map_html'], visible=True)
                                chat_history[-1]["content"] = f"🗺️ Generated map with {result_data['points_count']} observation points. Map displayed below."
                except:
                    pass  # Continue with original result if parsing fails
                
            except Exception as e:
                error_msg = f"Error: {str(e)}"
                print(f"Exception occurred: {error_msg}")
                print(f"Exception type: {type(e).__name__}")
                import traceback
                print(f"Traceback: {traceback.format_exc()}")
                chat_history.append({"role": "assistant", "content": error_msg})
            
            yield chat_history, ""
        
        msg.submit(respond, [msg, chatbot, verbose_mode], [chatbot, msg])
        clear.click(lambda: None, None, chatbot, queue=False)

app = gr.mount_gradio_app(app, demo, path="/gradio", auth_dependency=get_user)

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=7860)
