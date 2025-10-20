# Chatbot Interface Infrastructure

This directory contains the Terraform code for deploying the Gradio chatbot interface infrastructure on AWS.

## Architecture

The infrastructure consists of the following components:

- **VPC**: A Virtual Private Cloud with public and private subnets across multiple availability zones with NAT Gateway for outbound internet access
- **ECS**: Fargate clusters running both the Gradio UI and MCP server containers
- **ALB**: An Application Load Balancer with stickiness enabled for session persistence
- **Cognito**: A User Pool integrated with Entra ID (Azure AD) via SAML federation for SSO authentication
- **IAM**: Roles and policies for ECS tasks and Lambda functions
- **ECR**: Repositories for the Gradio UI and MCP server container images
- **Lambda**: Function for Bedrock Agent to MCP server integration

## File Structure

- `main.tf`: Provider configuration and locals
- `variables.tf`: Input variables
- `outputs.tf`: Output values
- `networking.tf`: VPC and security groups
- `ec2.tf`: EC2 instance for MCP server
- `ecs.tf`: ECS cluster, task definition, and service
- `alb.tf`: Application Load Balancer
- `cognito.tf`: Cognito User Pool
- `iam.tf`: IAM roles and policies

## Usage

### Prerequisites

- Terraform 1.0.0 or later
- AWS CLI configured with appropriate permissions
- SSH key pair for EC2 instance

### Update Lambda Package
Run the following at the main repo directory:
```
function_name="mcp_agent" path_cwd="$PWD/lambda" runtime="python3" bash lambda/scripts/create_pkg.sh
```

### Deployment

1. Initialize Terraform with S3 backend:

```bash
cd infra/2-chatbot-interface
source .env.dev
export PROJECT_CODE=FPEI2606
export PROJECT_NAME=data-platform-mcp
export ENVIRONMENT=dev
export AWS_ACCOUNT_ID=$(aws sts get-caller-identity --query Account --output text)
terraform init -backend-config="bucket=${PROJECT_NAME}-${ENVIRONMENT}-${AWS_ACCOUNT_ID}-terraform-state" -backend-config="key=${PROJECT_CODE}/${PROJECT_NAME}/${ENVIRONMENT}.tfstate"
```

2. Review the plan:

```bash
terraform plan -out=plan.tfplan -var="environment=${ENVIRONMENT}" -var="mongo_uri=${MONGODB_URI}" -var="mongo_db=${MONGODB_DB}"
```

3. Apply the changes:

```bash
terraform apply plan.tfplan
```

### Post-Deployment: Build and Deploy Containers

#### Deploy Gradio UI
```bash
cd src/gradio_ui

# Build and push Docker image
docker build -t gradio-ui:latest .
aws ecr get-login-password --region ap-southeast-2 | docker login --username AWS --password-stdin 290945446496.dkr.ecr.ap-southeast-2.amazonaws.com
docker tag gradio-ui:latest 290945446496.dkr.ecr.ap-southeast-2.amazonaws.com/data-platform-mcp-dev-gradio-ui:latest
docker push 290945446496.dkr.ecr.ap-southeast-2.amazonaws.com/data-platform-mcp-dev-gradio-ui:latest

# Force ECS deployment
aws ecs update-service \
  --cluster data-platform-mcp-dev-cluster \
  --service data-platform-mcp-dev-gradio-ui-service \
  --force-new-deployment \
  --region ap-southeast-2
```

#### Deploy MCP Server
```bash
cd src/mcp_server

# Build and push Docker image
docker build -t mcp-server:latest .
aws ecr get-login-password --region ap-southeast-2 | docker login --username AWS --password-stdin 290945446496.dkr.ecr.ap-southeast-2.amazonaws.com
docker tag mcp-server:latest 290945446496.dkr.ecr.ap-southeast-2.amazonaws.com/data-platform-mcp-dev-mcp-server:latest
docker push 290945446496.dkr.ecr.ap-southeast-2.amazonaws.com/data-platform-mcp-dev-mcp-server:latest

# Force ECS deployment
aws ecs update-service \
  --cluster data-platform-mcp-dev-cluster \
  --service data-platform-mcp-dev-mcp-server \
  --force-new-deployment \
  --region ap-southeast-2
```

### Environment Variables

The infrastructure supports different environments (dev, test, prod) by appending the environment name to resource names. This allows you to deploy multiple environments without conflicts.

Example:

```bash
terraform plan -var="environment=dev"
terraform plan -var="environment=test"
terraform plan -var="environment=prod"
```

## MongoDB Integration

This infrastructure is designed to work with MongoDB databases in the ap-southeast-2 region to minimize cross-region data transfer costs. The MCP server includes both a custom implementation and the official MongoDB MCP server from GitHub.

## Cross-Region Bedrock Inference

The infrastructure includes IAM policies that allow cross-region access to AWS Bedrock services. This is necessary because some Bedrock models (like Claude) are only available in specific regions (e.g., us-east-1) while your infrastructure is deployed in ap-southeast-2.

The MCP server code is designed to handle cross-region model inference by creating region-specific Bedrock clients as needed.

## Bedrock Agent

This infrastructure includes a Terraform-managed AWS Bedrock agent that can interact with the MCP server. The agent is created with:

- A Lambda function that forwards requests to the MCP server
- An action group with an OpenAPI schema for the MCP API
- An agent alias for deployment
- Appropriate IAM roles and policies

The agent ID and alias ID are automatically stored in SSM Parameter Store for use by the application. This approach follows Infrastructure as Code (IaC) best practices by managing the Bedrock agent through Terraform rather than manual console configuration.

## Configuration Management

This infrastructure uses AWS Systems Manager Parameter Store for configuration management. All configuration parameters are stored in SSM under the `/remote-mcp-server/` prefix. This approach provides several benefits:

1. Secure storage of sensitive information like database credentials
2. Centralized configuration management
3. No need to rebuild containers when configuration changes
4. Easy integration with AWS services

The following parameters are managed by Terraform:

- `/remote-mcp-server/aws-region`
- `/remote-mcp-server/mcp-server-url`
- `/remote-mcp-server/mongodb-mcp-server-url`
- `/remote-mcp-server/cognito-user-pool-id`
- `/remote-mcp-server/cognito-client-id`
- `/remote-mcp-server/mongo-uri`
- `/remote-mcp-server/mongo-db`
- `/remote-mcp-server/bedrock-agent-id`
- `/remote-mcp-server/bedrock-agent-alias-id`

You can set these parameters when planning the Terraform configuration:

```bash
terraform plan -var="mongo_uri=mongodb://username:password@hostname:27017" -var="bedrock_agent_id=your-agent-id"

## Authentication with Entra ID

The application uses Cognito integrated with Entra ID (Azure AD) via SAML federation for Single Sign-On (SSO).

### How It Works

1. User visits the application URL
2. Clicks "Login with Entra ID"
3. Redirected to Cognito hosted UI
4. Cognito redirects to Entra ID for authentication
5. After successful authentication, user is redirected back to the application
6. Session is established with encrypted cookies

### User Management

**No manual user creation required!** Users are automatically added to the Cognito User Pool when they first log in through Entra ID, provided they are members of the authorized Azure AD group.

### Session Persistence

The application uses:
- **Persistent SECRET_KEY**: Generated by Terraform and stored as environment variable to ensure sessions survive container restarts
- **ALB Stickiness**: Enabled on the target group to route requests from the same user to the same ECS task
- **Session Duration**: 1 hour (configurable in `app.py`)

### Troubleshooting Authentication

If users are redirected back to login after successful authentication:

1. **Check ALB stickiness is enabled**:
```bash
aws elbv2 describe-target-groups \
  --names data-platform-mcp-dev-tg \
  --region ap-southeast-2 \
  --query 'TargetGroups[0].StickinessEnabled'
```

2. **Check session secret is set**:
```bash
aws ecs describe-task-definition \
  --task-definition data-platform-mcp-dev-gradio-ui \
  --region ap-southeast-2 \
  --query 'taskDefinition.containerDefinitions[0].environment[?name==`SESSION_SECRET_KEY`]'
```

3. **View application logs**:
```bash
aws logs tail /ecs/data-platform-mcp-dev-gradio-ui --follow --region ap-southeast-2
```

Look for:
- `"User logged in and saved to session: {...}"`
- `"Session user found: {...}"`
- `"OAuth error: ..."`

## MongoDB Connection

The MCP server connects to MongoDB Atlas through the NAT Gateway. Connection timeouts are set to 30 seconds to accommodate network latency.

### Troubleshooting MongoDB Connection

If MongoDB queries fail with DNS errors:

1. **Verify NAT Gateway exists**:
```bash
aws ec2 describe-nat-gateways \
  --filter "Name=tag:Name,Values=*data-platform-mcp-dev*" \
  --region ap-southeast-2
```

2. **Check MongoDB Atlas IP whitelist**:
   - Ensure `0.0.0.0/0` is in the IP Access List, or
   - Add the NAT Gateway's Elastic IP

3. **Verify connection string**:
   - Check `.env.dev` has correct `MONGODB_URI`
   - Ensure it's passed to Terraform: `-var="mongo_uri=${MONGODB_URI}"`

## Health Checks

- **Gradio UI**: `/health` endpoint returns `{"status": "healthy"}`
- **MCP Server**: `/health` endpoint (port 8000)
- **ALB Health Check**: Configured to use `/health` path with 200 status code

## Outputs

After deployment, Terraform will output:

- ALB DNS name for accessing the Gradio UI
- Cognito User Pool ID and Client ID
- ECR repository URLs
- VPC ID and subnet IDs
- Bedrock Agent ID and Alias ID