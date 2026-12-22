# OpenTofu for the single production VM (SRS 13.3). PREPARED ONLY: Akul runs `tofu apply`
# with his own OCI account (docs/demos/M1-deploy-steps.md). Everything here fits the OCI
# Always Free tier (A1 Flex up to 4 OCPU / 24 GB, 200 GB block storage, 20 GB object storage).
terraform {
  required_version = ">= 1.9.0"
  required_providers {
    oci = {
      source  = "oracle/oci"
      version = "~> 10.0"
    }
  }
}

# Credentials come from ~/.oci/config (created with `oci setup config` or the console's
# "Add API key" page). Nothing secret is stored in this repository or in variables.
provider "oci" {
  auth                = "APIKey"
  config_file_profile = var.oci_profile
  region              = var.region
}
