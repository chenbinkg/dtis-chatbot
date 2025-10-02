# Cognito User Pool for Authentication
resource "aws_cognito_user_pool" "main" {
  name = "${local.name_prefix}-user-pool"
  
  username_attributes      = ["email"]
  auto_verified_attributes = ["email"]
  
  password_policy {
    minimum_length    = 8
    require_lowercase = true
    require_numbers   = true
    require_symbols   = true
    require_uppercase = true
  }
  
  lifecycle {
    ignore_changes = [schema]
  }
  
  tags = local.tags
}

resource "aws_cognito_user_pool_client" "client" {
  name                = "${local.name_prefix}-client"
  user_pool_id        = aws_cognito_user_pool.main.id
  generate_secret     = false
  explicit_auth_flows = ["ALLOW_USER_PASSWORD_AUTH", "ALLOW_REFRESH_TOKEN_AUTH"]
  
  # OAuth configuration for SSO
  allowed_oauth_flows                  = ["code"]
  allowed_oauth_scopes                 = ["openid", "email"]
  allowed_oauth_flows_user_pool_client = true
  callback_urls                        = ["https://${aws_lb.main.dns_name}/callback"]
  logout_urls                          = ["https://${aws_lb.main.dns_name}"]
  supported_identity_providers         = ["EntraIDP", "COGNITO"]
}

resource "aws_cognito_user_pool_domain" "main" {
  domain       = "${local.name_prefix}-auth"
  user_pool_id = aws_cognito_user_pool.main.id
}

