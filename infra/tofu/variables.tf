variable "oci_profile" {
  description = "Profile name in ~/.oci/config."
  type        = string
  default     = "DEFAULT"
}

variable "region" {
  description = "OCI home region, for example eu-frankfurt-1."
  type        = string
}

variable "compartment_ocid" {
  description = "Compartment for every resource (the tenancy OCID uses the root compartment)."
  type        = string
}

variable "ssh_public_key" {
  description = "Public SSH key for the `ubuntu` user (the deploy workflow uses its private half)."
  type        = string
}

variable "admin_cidr" {
  description = "CIDR allowed to reach SSH (port 22). Use your own IP /32, or 0.0.0.0/0 for GitHub Actions runners (key-only SSH)."
  type        = string
  default     = "0.0.0.0/0"
}

variable "ocpus" {
  type    = number
  default = 2
}

variable "memory_gb" {
  type    = number
  default = 12
}

variable "data_volume_gb" {
  description = "Block volume for Postgres, model files and k3s local-path storage."
  type        = number
  default     = 100
}

variable "k3s_version" {
  type    = string
  default = "v1.37.4+k3s1"
}

variable "cert_manager_version" {
  type    = string
  default = "v1.22.0"
}

variable "kernels_apparmor" {
  description = "ADR-006 (accepted, option A): complain first; enforce once the kernels smoke job logs no denials. off = profiles copied, nothing loaded."
  type        = string
  default     = "complain"
  validation {
    condition     = contains(["off", "complain", "enforce"], var.kernels_apparmor)
    error_message = "kernels_apparmor must be off, complain or enforce."
  }
}

variable "backup_bucket" {
  type    = string
  default = "syncbud-backups"
}
