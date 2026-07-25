/**
 * CNC Shop Copilot - Generate PDF
 *
 * n8n workflow ID: zgAFIdfdnOtgOc1q
 * URL: https://abdulrahman08.app.n8n.cloud/workflow/zgAFIdfdnOtgOc1q
 * (Supersedes the Phase 4 Chat Trigger draft, archived as WuYOBgwEJ1GiJaLo.)
 *
 * Chat-driven (over WhatsApp) quotation PDF retrieval. Confirms the
 * quotation exists via GET /api/v1/quotations/{number}, then calls
 * POST /api/v1/quotations/{number}/pdf, which is expected to return
 * { pdf_url } once Phase 7 implements ReportLab-based PDF generation.
 *
 * IMPORTANT: /api/v1/quotations/{number}/pdf does not exist yet (Phase 7
 * dependency). This workflow will 404 on that call until Phase 7 lands --
 * that is expected, not a bug in this workflow.
 *
 * Backend URL is hardcoded to https://cnc-shop-copilot.onrender.com in the
 * Get Quotation / Generate Quotation PDF nodes (n8n Cloud doesn't expose OS
 * environment variables) -- update those if the backend is redeployed.
 * See new-quotation.ts for the other required credentials (this workflow
 * doesn't need Supabase Storage, only WhatsApp Business Cloud, OpenAI, and
 * CNC Backend API Key).
 */

import { workflow, node, trigger, sticky, newCredential, placeholder, languageModel, memory, tool, fromAi, nodeJson, expr } from '@n8n/workflow-sdk';

const whatsAppTrigger = trigger({
  type: 'n8n-nodes-base.whatsAppTrigger',
  version: 1,
  config: {
    name: 'WhatsApp Trigger',
    parameters: { updates: ['messages'] },
    credentials: { whatsAppTriggerApi: newCredential('WhatsApp Business Cloud') }
  },
  output: [{ messages: [{ from: '911234567890', type: 'text', text: { body: 'Send me the PDF for Q-2026-0100' } }] }]
});

const openAiModel = languageModel({
  type: '@n8n/n8n-nodes-langchain.lmChatOpenAi',
  version: 1.3,
  config: {
    name: 'OpenAI Model',
    parameters: { model: { __rl: true, mode: 'list', value: 'gpt-5-mini' } },
    credentials: { openAiApi: newCredential('OpenAI') }
  }
});

const conversationMemory = memory({
  type: '@n8n/n8n-nodes-langchain.memoryBufferWindow',
  version: 1.4,
  config: {
    name: 'Conversation Memory',
    parameters: { sessionIdType: 'customKey', sessionKey: nodeJson(whatsAppTrigger, 'messages.0.from'), contextWindowLength: 10 }
  }
});

const getQuotationTool = tool({
  type: 'n8n-nodes-base.httpRequestTool',
  version: 4.4,
  config: {
    name: 'Get Quotation',
    parameters: {
      method: 'GET',
      url: expr(
        "https://cnc-shop-copilot.onrender.com/api/v1/quotations/{{ $fromAI('quotation_number', 'The quotation number to look up, e.g. Q-2026-0001', 'string') }}"
      ),
      authentication: 'genericCredentialType',
      genericAuthType: 'httpHeaderAuth',
      sendHeaders: true,
      specifyHeaders: 'keypair',
      headerParameters: {
        parameters: [{ name: 'X-Employee-Phone', value: expr("{{ $('WhatsApp Trigger').item.json.messages[0].from }}") }]
      }
    },
    credentials: { httpHeaderAuth: newCredential('CNC Backend API Key') }
  }
});

const generatePdfTool = tool({
  type: 'n8n-nodes-base.httpRequestTool',
  version: 4.4,
  config: {
    name: 'Generate Quotation PDF',
    parameters: {
      method: 'POST',
      url: expr(
        "https://cnc-shop-copilot.onrender.com/api/v1/quotations/{{ $fromAI('quotation_number', 'The quotation number to generate a PDF for, e.g. Q-2026-0001', 'string') }}/pdf"
      ),
      authentication: 'genericCredentialType',
      genericAuthType: 'httpHeaderAuth',
      sendHeaders: true,
      specifyHeaders: 'keypair',
      headerParameters: {
        parameters: [{ name: 'X-Employee-Phone', value: expr("{{ $('WhatsApp Trigger').item.json.messages[0].from }}") }]
      }
    },
    credentials: { httpHeaderAuth: newCredential('CNC Backend API Key') }
  }
});

const pdfAgent = node({
  type: '@n8n/n8n-nodes-langchain.agent',
  version: 3.1,
  config: {
    name: 'PDF Assistant',
    parameters: {
      promptType: 'define',
      text: expr('{{ $json.messages[0].text.body }}'),
      options: {
        systemMessage:
          'You are the CNC Shop Copilot PDF assistant. Employees ask you over WhatsApp for a printable PDF of a quotation.\n\n' +
          'Ask for the quotation number if the employee has not given one. Call Get Quotation first to confirm it ' +
          'exists -- if not found, tell the employee plainly and ask them to double check the number. ' +
          'Once confirmed, call Generate Quotation PDF and reply with the resulting PDF link. ' +
          'This capability depends on Phase 7 (PDF generation) of the project -- if the Generate Quotation PDF tool ' +
          'errors because the endpoint does not exist yet, tell the employee that PDF generation is not available yet.'
      }
    },
    subnodes: { model: openAiModel, memory: conversationMemory, tools: [getQuotationTool, generatePdfTool] }
  },
  output: [{ output: "Here's your PDF for Q-2026-0100: https://storage.example.com/quotations/Q-2026-0100.pdf" }]
});

const sendReply = node({
  type: 'n8n-nodes-base.whatsApp',
  version: 1.1,
  config: {
    name: 'Send WhatsApp Reply',
    parameters: {
      resource: 'message',
      operation: 'send',
      phoneNumberId: placeholder('Your WhatsApp Business phone number ID from the Meta App dashboard'),
      recipientPhoneNumber: expr("{{ $('WhatsApp Trigger').item.json.messages[0].from }}"),
      messageType: 'text',
      textBody: expr('{{ $json.output }}')
    },
    credentials: { whatsAppApi: newCredential('WhatsApp Business Cloud') }
  },
  output: [{ messages: [{ id: 'wamid.reply123' }] }]
});

const phaseNote = sticky(
  '## Setup + Phase 7 handoff\n' +
    '- Credentials: "WhatsApp Business Cloud" (whatsAppTriggerApi + whatsAppApi), "OpenAI", "CNC Backend API Key".\n' +
    '- Env var: FASTAPI_BASE_URL.\n' +
    "- Fill in Send WhatsApp Reply's phoneNumberId placeholder with your Business phone number ID.\n" +
    '- Generate Quotation PDF calls POST /api/v1/quotations/{quotation_number}/pdf, which does not exist until ' +
    'Phase 7. It is expected to 404 until then -- this is not a bug in this workflow. Once Phase 7 lands, this ' +
    'endpoint should generate the PDF (ReportLab), store it, and return { pdf_url } so this workflow needs no changes.\n' +
    "- Consider sending the PDF as a WhatsApp media attachment (whatsApp node's document-send operation) instead " +
    'of a text link once Phase 7 exists, for a better employee experience.',
  [whatsAppTrigger, pdfAgent, sendReply],
  { color: 5 }
);

export default workflow('cnc-generate-pdf', 'CNC Shop Copilot - Generate PDF')
  .add(whatsAppTrigger)
  .to(pdfAgent)
  .to(sendReply)
  .add(phaseNote);
