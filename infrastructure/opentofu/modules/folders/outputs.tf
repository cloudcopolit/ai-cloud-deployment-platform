output "file_system_id" {
  description = "File system with the folders."
  value       = aws_efs_file_system.this.id

  # a container that starts sooner finds no way to the file system
  depends_on = [aws_efs_mount_target.this]
}

output "access_points" {
  description = "Entrance to each folder."
  value       = { for name, point in aws_efs_access_point.this : name => point.id }
}
