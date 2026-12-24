# Folders that outlive their containers and that several of them use at once. Paid by what is in them.

resource "aws_efs_file_system" "this" { # nosemgrep: terraform.aws.security.aws-efs-filesystem-encrypted-with-cmk.aws-efs-filesystem-encrypted-with-cmk
  creation_token  = "${var.name_prefix}-folders"
  encrypted       = true
  throughput_mode = "elastic"
  tags            = { Name = "${var.name_prefix}-folders" }

  lifecycle_policy {
    transition_to_ia = "AFTER_30_DAYS"
  }
}

resource "aws_efs_backup_policy" "this" {
  file_system_id = aws_efs_file_system.this.id

  backup_policy {
    status = var.backups ? "ENABLED" : "DISABLED"
  }
}

resource "aws_efs_mount_target" "this" {
  count           = 2
  file_system_id  = aws_efs_file_system.this.id
  subnet_id       = var.subnet_ids[count.index]
  security_groups = [var.security_group_id]
}

# Whatever user a container runs as, it writes as the owner of the folder.
resource "aws_efs_access_point" "this" {
  for_each       = toset(var.folders)
  file_system_id = aws_efs_file_system.this.id
  tags           = { Name = "${var.name_prefix}-${each.key}" }

  posix_user {
    uid = 0
    gid = 0
  }

  root_directory {
    path = "/${each.key}"

    creation_info {
      owner_uid   = 0
      owner_gid   = 0
      permissions = "0777"
    }
  }
}
