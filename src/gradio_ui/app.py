import os
import json
import boto3
import gradio as gr
import requests
import base64
from auth import verify_token, get_token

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
BEDROCK_AGENT_ID = get_ssm_parameter('/remote-mcp-server/bedrock-agent-id')
BEDROCK_AGENT_ALIAS_ID = get_ssm_parameter('/remote-mcp-server/bedrock-agent-alias-id')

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

def authenticate(username, password):
    """Authenticate user with Cognito"""
    try:
        token = get_token(username, password, COGNITO_CLIENT_ID)
        return True, token
    except Exception as e:
        return False, str(e)



# Create Gradio interface
with gr.Blocks(title="Data Platform Chatbot") as demo:
    gr.Markdown("# Data Platform Chatbot")
    gr.Markdown("Connect with MongoDB through our MCP server")
    gr.Markdown("Disclaimer: Please note that chatbot responses may not always be accurate or reliable. Always verify critical information independently.")
    
    with gr.Tab("Login"):
        username_input = gr.Textbox(label="Username")
        password_input = gr.Textbox(label="Password", type="password")
        login_button = gr.Button("Login")
        login_output = gr.Textbox(label="Status")
        token_state = gr.State("")
        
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
        
        def respond(message, chat_history, token, verbose):
            if not token:
                return chat_history + [{"role": "assistant", "content": "Please login first"}], ""
            
            # Add user message to history
            chat_history.append({"role": "user", "content": message})
            
            # Get response from MCP server via Bedrock agent
            try:
                print(f"Invoking Bedrock Agent - ID: {BEDROCK_AGENT_ID}, Alias: {BEDROCK_AGENT_ALIAS_ID}")
                print(f"Message: {message}, Show Reasoning: {verbose}")
                # enhanced_message = message
                
                # # Use a unique session ID to avoid cached agent state
                # import uuid
                # session_id = f"gradio-{str(uuid.uuid4())[:8]}"
                # Use unique session for each request to avoid context overflow
                import uuid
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

                
                response = bedrock_agent.invoke_agent(
                    agentId=BEDROCK_AGENT_ID,
                    agentAliasId=BEDROCK_AGENT_ALIAS_ID,
                    inputText=enhanced_message,
                    sessionId=session_id,
                    enableTrace=True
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
                                    print(f"Chunk text: {chunk_text}")
                                    result_text += chunk_text
                            elif 'trace' in event:
                                # Check if this trace contains the final response
                                trace_outer = event.get('trace', {})
                                trace_inner = trace_outer.get('trace', {})
                                orchestration_trace = trace_inner.get('orchestrationTrace', {})
                                
                                # Capture reasoning steps for verbose mode
                                if verbose and 'modelInvocationOutput' in orchestration_trace:
                                    model_output = orchestration_trace['modelInvocationOutput']
                                    if 'rawResponse' in model_output and 'content' in model_output['rawResponse']:
                                        content_json = json.loads(model_output['rawResponse']['content'])
                                        content_array = content_json.get("content", [])
                                        # Extract thinking content from the content array
                                        import re
                                        # print("content array length: ", len(content_array))
                                        if content_array:
                                            for content_item in content_array:
                                                if 'text' in content_item:
                                                    text_content = content_item.get("text", "")
                                                    # print(f"Text content: {text_content}")
                                                    if text_content:
                                                        if '</thinking>' in text_content:
                                                            thinking_match = re.search(r'<thinking>(.*?)</thinking>', text_content, re.DOTALL)
                                                            if thinking_match:
                                                                thinking_text = thinking_match.group(1).strip()
                                                                reasoning_steps.append(f"🤔 **Agent Thinking**: {thinking_text}")
                                                                # print(f"Thinking text: {thinking_text}")
                                                        if '</answer>' in text_content:
                                                            answer_match = re.search(r'<answer>(.*?)</answer>', text_content, re.DOTALL)
                                                            if answer_match:
                                                                answer_text = answer_match.group(1).strip()
                                                                reasoning_steps.append(f"💡 **Agent Answer**: {answer_text[:100]}...")
                                                                # print(f"Answer text: {answer_text}")

                                
                                # Capture tool results for verbose mode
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
                                                    reasoning_steps.append(f"✅ **Tool Result**: {str(result_data)[:100]}...")
                                                else:
                                                    reasoning_steps.append(f"❌ **Tool Error**: {tool_result.get('message', 'Unknown error')}")
                                            except:
                                                reasoning_steps.append(f"📄 **Tool Output**: {action_output['text'][:100]}...")
                                
                                # print(f"Trace event: {trace}")  # Comment out to reduce log noise
                    except Exception as stream_error:
                        print(f"Error processing stream: {stream_error}")
                        result_text = f"Stream processing error: {str(stream_error)}"
                    
                    # Add reasoning steps if verbose mode is enabled
                    if verbose and reasoning_steps:
                        reasoning_text = "\n\n**🔍 Reasoning Process:**\n" + "\n".join(reasoning_steps) + "\n\n---\n\n"
                        result_text = reasoning_text + result_text
                    
                    result = result_text if result_text else "No response from agent"
                else:
                    result = "No completion in response"
                
                print(f"Final result: {result}")
                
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
                                
                                result = f"✅ Generated {result_data['filename']} with {result_data['rows']} rows. Download available below."
                            
                            elif 'map_html' in result_data:
                                # Handle map display
                                map_html.update(value=result_data['map_html'], visible=True)
                                result = f"🗺️ Generated map with {result_data['points_count']} observation points. Map displayed below."
                except:
                    pass  # Continue with original result if parsing fails
                
                # Add assistant response to history
                chat_history.append({"role": "assistant", "content": result})
                
            except Exception as e:
                error_msg = f"Error: {str(e)}"
                print(f"Exception occurred: {error_msg}")
                print(f"Exception type: {type(e).__name__}")
                import traceback
                print(f"Traceback: {traceback.format_exc()}")
                chat_history.append({"role": "assistant", "content": error_msg})
            
            return chat_history, ""
        
        msg.submit(respond, [msg, chatbot, token_state, verbose_mode], [chatbot, msg])
        clear.click(lambda: None, None, chatbot, queue=False)
        
    login_button.click(
        authenticate,
        [username_input, password_input],
        [login_output, token_state]
    )

if __name__ == "__main__":
    demo.launch(server_name="0.0.0.0", server_port=7860)