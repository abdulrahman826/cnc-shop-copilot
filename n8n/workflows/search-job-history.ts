/**
 * CNC Shop Copilot - Search Job History
 *
 * n8n workflow ID: FfjF2hUjGRU5IgPl
 * URL: https://abdulrahman08.app.n8n.cloud/workflow/FfjF2hUjGRU5IgPl
 * (Supersedes the Phase 4 Chat Trigger draft, archived as jhTFCLeBDkSy7Fqn.)
 *
 * Chat-driven (over WhatsApp) search of quotation history by customer name,
 * quotation number, and/or date range, via FastAPI's GET /api/v1/quotations.
 *
 * Backend URL is hardcoded to https://cnc-shop-copilot.onrender.com in the
 * Search Quotations node (n8n Cloud doesn't expose OS environment
 * variables) -- update it if the backend is redeployed.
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
  output: [{ messages: [{ from: '911234567890', type: 'text', text: { body: 'Find quotations for Sharma Industries' } }] }]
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

const searchQuotationsTool = tool({
  type: 'n8n-nodes-base.httpRequestTool',
  version: 4.4,
  config: {
    name: 'Search Quotations',
    parameters: {
      method: 'GET',
      // Hardcoded (n8n Cloud has no OS env vars) -- update if redeployed.
      url: 'https://cnc-shop-copilot.onrender.com/api/v1/quotations',
      authentication: 'genericCredentialType',
      genericAuthType: 'httpHeaderAuth',
      sendHeaders: true,
      specifyHeaders: 'keypair',
      headerParameters: {
        parameters: [{ name: 'X-Employee-Phone', value: expr("{{ $('WhatsApp Trigger').item.json.messages[0].from }}") }]
      },
      sendQuery: true,
      specifyQuery: 'keypair',
      queryParameters: {
        parameters: [
          { name: 'customer_name', value: fromAi('customer_name', 'Filter by customer name (partial match) -- omit if not searching by customer', 'string') },
          { name: 'quotation_number', value: fromAi('quotation_number', 'Filter by quotation number (partial match) -- omit if not searching by number', 'string') },
          { name: 'date_from', value: fromAi('date_from', 'Only quotations on or after this date (YYYY-MM-DD) -- omit if not filtering by date', 'string') },
          { name: 'date_to', value: fromAi('date_to', 'Only quotations on or before this date (YYYY-MM-DD) -- omit if not filtering by date', 'string') }
        ]
      }
    },
    credentials: { httpHeaderAuth: newCredential('CNC Backend API Key') }
  }
});

const searchAgent = node({
  type: '@n8n/n8n-nodes-langchain.agent',
  version: 3.1,
  config: {
    name: 'Job History Assistant',
    parameters: {
      promptType: 'define',
      text: expr('{{ $json.messages[0].text.body }}'),
      options: {
        systemMessage:
          'You are the CNC Shop Copilot job history assistant. Employees ask you over WhatsApp to find past quotations by ' +
          'customer name, quotation number, and/or date range.\n\n' +
          'Ask the employee what they want to search by if it is not clear from their message. Call Search Quotations ' +
          'with whichever filters they gave -- never invent a customer name, quotation number, or date. ' +
          'Present results as a short list: quotation number, customer name, date, and final total for each match. ' +
          'If there are no matches, say so plainly and ask if they want to try a different search.'
      }
    },
    subnodes: { model: openAiModel, memory: conversationMemory, tools: [searchQuotationsTool] }
  },
  output: [{ output: 'Found 1 quotation: Q-2026-0100, Sharma Industries, 2026-01-15, total 1383.13' }]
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

const setupNote = sticky(
  '## Setup required before activating\n' +
    '- Credentials: "WhatsApp Business Cloud" (whatsAppTriggerApi + whatsAppApi), "OpenAI", "CNC Backend API Key".\n' +
    '- Env var: FASTAPI_BASE_URL.\n' +
    "- Fill in Send WhatsApp Reply's phoneNumberId placeholder with your Business phone number ID.",
  [whatsAppTrigger, searchAgent, sendReply],
  { color: 5 }
);

export default workflow('cnc-search-job-history', 'CNC Shop Copilot - Search Job History')
  .add(whatsAppTrigger)
  .to(searchAgent)
  .to(sendReply)
  .add(setupNote);
