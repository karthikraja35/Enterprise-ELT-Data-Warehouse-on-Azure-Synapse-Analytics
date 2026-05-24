variable "project"           { type = string; default = "eltdw" }
variable "env"               { type = string }
variable "location"          { type = string; default = "eastus" }
variable "sql_admin_login"   { type = string; sensitive = true }
variable "sql_admin_password"{ type = string; sensitive = true }
variable "github_org"        { type = string }
variable "github_repo"       { type = string }
