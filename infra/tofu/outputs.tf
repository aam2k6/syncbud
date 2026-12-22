output "public_ip" {
  description = "Point the DuckDNS subdomain here, and use it as DEPLOY_HOST."
  value       = oci_core_instance.vm.public_ip
}

output "ssh" {
  value = "ssh ubuntu@${oci_core_instance.vm.public_ip}"
}

output "backup_bucket" {
  value = "${data.oci_objectstorage_namespace.ns.namespace}/${oci_objectstorage_bucket.backups.name}"
}
