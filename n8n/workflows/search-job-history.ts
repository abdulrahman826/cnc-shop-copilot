/**
 * CNC Shop Copilot - Search Job History
 *
 * n8n workflow ID: jhTFCLeBDkSy7Fqn
 * URL: https://abdulrahman08.app.n8n.cloud/workflow/jhTFCLeBDkSy7Fqn
 *
 * Chat-driven search of quotation history by customer name, quotation
 * number, and/or date range, via FastAPI's GET /api/v1/quotations.
 *
 * See new-quotation.ts for required environment variable / credentials.
 */

import { workflow, node, trigger, sticky, newCredential, languageModel, memory, tool, fromAi, expr } from '@n8n/workflow-sdk';

const chatTrigger = trigger({
  type: '@n8n/n8n-nodes-langchain.chatTrigger',
  version: 1.4,
  config: {
    name: 'Employee Chat (test stand-in for WhatsApp)',
    parameters: {
      public: false,
      options: { responseMode: 'streaming', title: 'CNC Shop Copilot', subtitle: 'Search quotation history.' }
    }
  },
  output: [{ chatInput: 'Find quotations for Sharma Industries', sessionId: 'abc-123' }]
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
  config: { name: 'Conversation Memory', parameters: { sessionIdType: 'fromInput', contextWindowLength: 10 } }
});

const searchQuotationsTool = tool({
  type: 'n8n-nodes-base.httpRequestTool',
  version: 4.4,
  config: {
    name: 'Search Quotations',
    parameters: {
      method: 'GET',
      url: expr('{{ $env.FASTAPI_BASE_URL }}/api/v1/quotations'),
      authentication: 'genericCredentialType',
      genericAuthType: 'httpHeaderAuth',
      sendHeaders: true,
      specifyHeaders: 'keypair',
      headerParameters: {
        parameters: [
          {
            name: 'X-Employee-Phone',
            value: expr("{{ $('Employee Chat (test stand-in for WhatsApp)').item.json.sessionId }}")
          }
        ]
      },
      sendQuery: true,
      specifyQuery: 'keypair',
      queryParameters: {
        parameters: [
          {
            name: 'customer_name',
            value: fromAi('customer_name', 'Filter by customer name (partial match) -- omit if not searching by customer', 'string')
          },
          {
            name: 'quotation_number',
            value: fromAi('quotation_number', 'Filter by quotation number (partial match) -- omit if not searching by number', 'string')
          },
          {
            name: 'date_from',
            value: fromAi('date_from', 'Only quotations on or after this date (YYYY-MM-DD) -- omit if not filtering by date', 'string')
          },
          {
            name: 'date_to',
            value: fromAi('date_to', 'Only quotations on or before this date (YYYY-MM-DD) -- omit if not filtering by date', 'string')
          }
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
      promptType: 'auto',
      options: {
        systemMessage:
          'You are the CNC Shop Copilot job history assistant. Employees ask you to find past quotations by ' +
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

const phase5Note = sticky(
  '## Phase 5 handoff\n' +
    '- Swap "Employee Chat" for the WhatsApp Trigger node; the AI Agent and tool stay the same.\n' +
    '- X-Employee-Phone currently reuses the chat sessionId as a stand-in -- point it at ' +
    "nodeJson(whatsAppTrigger, 'messages.0.from') once on WhatsApp.",
  [chatTrigger, searchAgent],
  { color: 5 }
);

export default workflow('cnc-search-job-history', 'CNC Shop Copilot - Search Job History')
  .add(chatTrigger)
  .to(searchAgent)
  .add(phase5Note);
