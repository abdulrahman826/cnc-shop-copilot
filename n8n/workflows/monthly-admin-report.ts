/**
 * CNC Shop Copilot - Monthly Admin Report
 *
 * n8n workflow ID: mR20SB5AOhCFcfIT
 * URL: https://abdulrahman08.app.n8n.cloud/workflow/mR20SB5AOhCFcfIT
 * (Supersedes the Phase 4 draft with no delivery channel, archived as
 * tvUgYYrjkZy70956.)
 *
 * Runs on the 1st of every month at 08:00, fetches FastAPI's
 * GET /api/v1/admin/reports/monthly for the PREVIOUS calendar month,
 * formats it into readable text, and now (Phase 5) sends it to the admin
 * via WhatsApp -- resolving the Phase 4 open item where this workflow had
 * no delivery channel (WhatsApp send wasn't available yet).
 *
 * Requires (configure in n8n before activating):
 * - Backend URL is hardcoded to https://cnc-shop-copilot.onrender.com in
 *   the Fetch Monthly Admin Report node (n8n Cloud doesn't expose OS
 *   environment variables) -- update it if the backend is redeployed.
 * - Credential "CNC Backend API Key" (httpHeaderAuth), same as the other
 *   workflows
 * - Credential "WhatsApp Business Cloud" (whatsAppApi only -- this workflow
 *   has no trigger, so whatsAppTriggerApi isn't needed)
 * - Three placeholders filled in via the n8n UI: Fetch Monthly Admin
 *   Report's X-Employee-Phone (a real admin phone number, role=admin),
 *   Send Report to Admin's phoneNumberId (your Business phone number ID)
 *   and recipientPhoneNumber (who receives the report)
 */

import { workflow, node, trigger, sticky, newCredential, placeholder, expr } from '@n8n/workflow-sdk';

const monthlyScheduleTrigger = trigger({
  type: 'n8n-nodes-base.scheduleTrigger',
  version: 1.3,
  config: {
    name: 'Monthly on the 1st at 08:00',
    parameters: {
      rule: {
        interval: [
          { field: 'months', monthsInterval: 1, triggerAtDayOfMonth: 1, triggerAtHour: 8, triggerAtMinute: 0 }
        ]
      }
    }
  },
  output: [{}]
});

const fetchMonthlyReport = node({
  type: 'n8n-nodes-base.httpRequest',
  version: 4.4,
  config: {
    name: 'Fetch Monthly Admin Report',
    parameters: {
      method: 'GET',
      // Hardcoded (n8n Cloud has no OS env vars) -- update if redeployed.
      url: 'https://cnc-shop-copilot.onrender.com/api/v1/admin/reports/monthly',
      authentication: 'genericCredentialType',
      genericAuthType: 'httpHeaderAuth',
      sendHeaders: true,
      specifyHeaders: 'keypair',
      headerParameters: {
        parameters: [
          {
            name: 'X-Employee-Phone',
            value: placeholder(
              "Admin's WhatsApp phone number registered with role=admin in the backend, e.g. +91XXXXXXXXXX"
            )
          }
        ]
      },
      sendQuery: true,
      specifyQuery: 'keypair',
      queryParameters: {
        parameters: [
          { name: 'year', value: expr('{{ $now.minus({ months: 1 }).year }}') },
          { name: 'month', value: expr('{{ $now.minus({ months: 1 }).month }}') }
        ]
      }
    },
    credentials: { httpHeaderAuth: newCredential('CNC Backend API Key') }
  },
  output: [
    {
      year: 2026,
      month: 6,
      total_quotations: 42,
      total_jobs: 57,
      monthly_revenue: '184230.50',
      monthly_estimated_profit: '61200.00',
      most_used_material: 'Mild Steel',
      material_usage: [{ material_name: 'Mild Steel', job_count: 30, total_weight_kg: '412.500' }],
      top_customers: [{ customer_name: 'Acme Fabricators', quotation_count: 5, total_revenue: '20500.00' }]
    }
  ]
});

const formatReportText = node({
  type: 'n8n-nodes-base.set',
  version: 3.4,
  config: {
    name: 'Format Report Text',
    parameters: {
      mode: 'manual',
      includeOtherFields: true,
      assignments: {
        assignments: [
          {
            id: 'report-text',
            name: 'report',
            type: 'string',
            value: expr(
              'CNC Shop Copilot - Monthly Admin Report ({{ $json.month }}/{{ $json.year }})\n' +
                'Total quotations: {{ $json.total_quotations }}\n' +
                'Total jobs: {{ $json.total_jobs }}\n' +
                'Revenue: {{ $json.monthly_revenue }}\n' +
                'Estimated profit: {{ $json.monthly_estimated_profit }}\n' +
                'Most used material: {{ $json.most_used_material }}\n' +
                'Top customer: {{ $json.top_customers[0]?.customer_name ?? "N/A" }} ' +
                '({{ $json.top_customers[0]?.total_revenue ?? "0" }})'
            )
          }
        ]
      }
    }
  },
  output: [
    {
      report:
        'CNC Shop Copilot - Monthly Admin Report (6/2026)\nTotal quotations: 42\nTotal jobs: 57\n' +
        'Revenue: 184230.50\nEstimated profit: 61200.00\nMost used material: Mild Steel\n' +
        'Top customer: Acme Fabricators (20500.00)'
    }
  ]
});

const sendReportToAdmin = node({
  type: 'n8n-nodes-base.whatsApp',
  version: 1.1,
  config: {
    name: 'Send Report to Admin',
    parameters: {
      resource: 'message',
      operation: 'send',
      phoneNumberId: placeholder('Your WhatsApp Business phone number ID from the Meta App dashboard'),
      recipientPhoneNumber: placeholder(
        "Admin's WhatsApp phone number to receive the monthly report, e.g. +91XXXXXXXXXX"
      ),
      messageType: 'text',
      textBody: expr('{{ $json.report }}')
    },
    credentials: { whatsAppApi: newCredential('WhatsApp Business Cloud') }
  },
  output: [{ messages: [{ id: 'wamid.report123' }] }]
});

const setupNote = sticky(
  '## Setup required before activating\n' +
    '- Credentials: "WhatsApp Business Cloud" (whatsAppApi -- no trigger credential needed here, this workflow ' +
    'only sends), "CNC Backend API Key".\n' +
    '- Env var: FASTAPI_BASE_URL.\n' +
    "- Three placeholders to fill in: Fetch Monthly Admin Report's X-Employee-Phone (a real admin phone number, " +
    "role=admin in the users table), Send Report to Admin's phoneNumberId (your Business phone number ID) and " +
    'recipientPhoneNumber (who receives the report -- may be the same admin number or a distribution number).',
  [monthlyScheduleTrigger, fetchMonthlyReport, formatReportText, sendReportToAdmin],
  { color: 5 }
);

export default workflow('cnc-monthly-admin-report', 'CNC Shop Copilot - Monthly Admin Report')
  .add(monthlyScheduleTrigger)
  .to(fetchMonthlyReport)
  .to(formatReportText)
  .to(sendReportToAdmin)
  .add(setupNote);
