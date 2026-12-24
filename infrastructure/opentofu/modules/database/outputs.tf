output "identifier" {
  description = "RDS instance."
  value       = aws_db_instance.this.identifier
}

output "environment" {
  description = "Plain variables of the application."
  value = {
    DB_HOST = aws_db_instance.this.address
    DB_PORT = tostring(aws_db_instance.this.port)
    DB_NAME = aws_db_instance.this.db_name
    DB_USER = aws_db_instance.this.username
  }
}

output "secret_arn" {
  description = "Secret with DATABASE_URL and DB_PASSWORD."
  value       = aws_secretsmanager_secret.this.arn
  depends_on  = [aws_secretsmanager_secret_version.this]
}

output "password" {
  description = "For texts that hold the whole address of a database."
  value       = random_password.this.result
  sensitive   = true
}
