/**
 * CNC Shop Copilot - Monthly Admin Report
 *
 * n8n workflow ID: tvUgYYrjkZy70956
 * URL: https://abdulrahman08.app.n8n.cloud/workflow/tvUgYYrjkZy70956
 *
 * Runs on the 1st of every month at 08:00, fetches FastAPI's
 * GET /api/v1/admin/reports/monthly for the PREVIOUS calendar month, and
 * formats it into readable text.
 *
 * Delivery channel is an open Phase 5 decision -- the spec names WhatsApp
 * as the only interface and WhatsApp send isn't wired until Phase 5, and
 * no Slack/email channel was specified. See the in-workflow sticky note.
 *
 * Requires (configure in n8n before activating):
 * - Environment variable FASTAPI_BASE_URL
 * - Credential "CNC Backend API Key" (httpHeaderAuth), same as the other
 *   workflows
 * - The X-Employee-Phone header value replaced with a real admin user's
 *   phone number (role=admin) -- it's left as a placeholder() since a
 *   Schedule Trigger has no session/user context to read it from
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
      url: expr('{{ $env.FASTAPI_BASE_URL }}/api/v1/admin/reports/monthly'),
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

const deliveryNote = sticky(
  '## Delivery channel: Phase 5 decision\n' +
    'This workflow fetches and formats the report but does not yet send it anywhere -- there is no admin ' +
    'notification channel decided in the spec (WhatsApp send is Phase 5; no Slack/email channel was specified). ' +
    "Once Phase 5 wires WhatsApp send, add a WhatsApp Business Cloud node here sending {{ $json.report }} to the " +
    "admin's number. Until then, check this workflow's execution history for the formatted report each month.\n\n" +
    "X-Employee-Phone above is a placeholder -- fill it in with a real admin user's phone number " +
    "(role=admin in the users table) once this workflow is activated.",
  [monthlyScheduleTrigger, fetchMonthlyReport, formatReportText],
  { color: 5 }
);

export default workflow('cnc-monthly-admin-report', 'CNC Shop Copilot - Monthly Admin Report')
  .add(monthlyScheduleTrigger)
  .to(fetchMonthlyReport)
  .to(formatReportText)
  .add(deliveryNote);
