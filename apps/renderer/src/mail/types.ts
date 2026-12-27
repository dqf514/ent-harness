export interface MailAccount {
  id: string
  name: string
  email: string
  protocol: 'imap' | 'pop3' | 'exchange'
  username: string
  host: string
  port: number
  use_ssl: boolean
  smtp_host: string
  smtp_port: number
  smtp_security: 'ssl' | 'starttls' | 'none'
  client_id: string
  tenant: string
  enabled: boolean
  has_secret: boolean
  exchange_connected: boolean
  syncing: boolean
  last_sync_at: string | null
  last_error: string
}

export interface MailFolder {
  id: string
  account_id: string
  parent_id: string | null
  name: string
  kind: string
  remote_name: string
  sort_order: number
  message_count: number
  unread_count: number
}

export interface MailAttachment {
  id: string
  name: string
  content_type: string
  size: number
  url: string
}

export interface MailMessage {
  id: string
  account_id: string
  folder_id: string
  subject: string
  from_address: string
  from_name: string
  to: string[]
  cc: string[]
  bcc?: string[]
  snippet: string
  is_read: boolean
  is_starred: boolean
  is_draft: boolean
  allow_external_model: boolean
  has_attachments: boolean
  size: number
  received_at: string | null
  sent_at: string | null
  text_body?: string
  html_body?: string
  internet_message_id?: string
  rule_names?: string[]
  attachments?: MailAttachment[]
}

export interface MailRule {
  id: string
  account_id: string
  name: string
  enabled: boolean
  priority: number
  conditions: Record<string, unknown>
  actions: Record<string, unknown>
  updated_at: string | null
}
