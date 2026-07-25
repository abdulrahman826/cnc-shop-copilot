/**
 * CNC Shop Copilot - New Quotation
 *
 * n8n workflow ID: ekwBw288FT0LYcUp
 * URL: https://abdulrahman08.app.n8n.cloud/workflow/ekwBw288FT0LYcUp
 *
 * An AI-Agent-driven conversation that collects Customer Name, Material,
 * Thickness, Overall Length, Overall Width, and Quantity from the employee,
 * then calls FastAPI's POST /api/v1/quotations, which performs all weight
 * and cost calculation deterministically -- the agent never guesses a
 * dimension or computes a total itself.
 *
 * Uses n8n's built-in Chat Trigger as a stand-in for WhatsApp until Phase 5
 * wires the real WhatsApp Business Cloud trigger (see the in-workflow
 * sticky note for the exact handoff points).
 *
 * Requires (configure in n8n before activating):
 * - Environment variable FASTAPI_BASE_URL (e.g. https://api.example.com)
 * - Credential "OpenAI" (openAiApi)
 * - Credential "CNC Backend API Key" (httpHeaderAuth) -- header name
 *   X-API-Key, value matching the backend's INTERNAL_API_KEY
 */

import { workflow, node, trigger, sticky, newCredential, languageModel, memory, tool, fromAi, expr } from '@n8n/workflow-sdk';

const chatTrigger = trigger({
  type: '@n8n/n8n-nodes-langchain.chatTrigger',
  version: 1.4,
  config: {
    name: 'Employee Chat (test stand-in for WhatsApp)',
    parameters: {
      public: false,
      options: {
        responseMode: 'streaming',
        title: 'CNC Shop Copilot',
        subtitle: 'Start a chat to create a new quotation.',
        inputPlaceholder: 'Type your message...'
      }
    }
  },
  output: [{ chatInput: 'I need a quote for a new job', sessionId: 'abc-123' }]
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
    parameters: { sessionIdType: 'fromInput', contextWindowLength: 20 }
  }
});

const createQuotationTool = tool({
  type: 'n8n-nodes-base.httpRequestTool',
  version: 4.4,
  config: {
    name: 'Create Quotation',
    parameters: {
      method: 'POST',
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
      sendBody: true,
      contentType: 'json',
      specifyBody: 'json',
      jsonBody: {
        customer_name: fromAi('customer_name', "The customer's name for this quotation", 'string'),
        laser_charge_method: fromAi(
          'laser_charge_method',
          'Pricing method for laser cutting charges: one of flat_per_design, flat_per_job, per_kg, per_sheet. Ask the employee if unclear.',
          'string'
        ),
        designs: [
          {
            material_name: fromAi('material_name', 'Name of the material, e.g. Mild Steel, Aluminium', 'string'),
            uploaded_file_url: fromAi(
              'uploaded_file_url',
              "URL of the employee's uploaded design file",
              'string'
            ),
            thickness: fromAi('thickness', 'Material thickness in millimetres', 'number'),
            length: fromAi('length', 'Overall length of the design in millimetres', 'number'),
            width: fromAi('width', 'Overall width of the design in millimetres', 'number'),
            quantity: fromAi('quantity', 'Number of pieces to cut', 'number')
          }
        ]
      }
    },
    credentials: { httpHeaderAuth: newCredential('CNC Backend API Key') }
  }
});

const quotationAgent = node({
  type: '@n8n/n8n-nodes-langchain.agent',
  version: 3.1,
  config: {
    name: 'Quotation Assistant',
    parameters: {
      promptType: 'auto',
      options: {
        systemMessage:
          'You are the CNC Shop Copilot quotation assistant, helping a shop employee create a new laser-cutting quotation over WhatsApp.\n\n' +
          'You must collect ALL of the following from the employee before creating a quotation. NEVER guess, assume, or invent any of these values -- always ask the employee directly and wait for their answer:\n' +
          '- Customer name\n' +
          '- Material name (e.g. Mild Steel, Aluminium)\n' +
          '- Thickness in millimetres\n' +
          '- Overall length in millimetres\n' +
          '- Overall width in millimetres\n' +
          '- Quantity (number of pieces)\n' +
          '- Which laser cutting charge method to use: flat_per_design, flat_per_job, per_kg, or per_sheet\n' +
          "- The uploaded design file's URL\n\n" +
          'Once you have ALL of these values, call the Create Quotation tool exactly once with the complete data -- never call it with partial information. ' +
          'After the tool returns, reply with the quotation number, estimated weight, and final total in a clear, friendly message. ' +
          "If the tool returns an error (for example an unknown material, or no laser cutting rate configured yet for the chosen method), explain the problem plainly and ask the employee how they'd like to proceed. " +
          'Never perform any weight or cost calculation yourself -- the tool is the only source of those numbers.'
      }
    },
    subnodes: { model: openAiModel, memory: conversationMemory, tools: [createQuotationTool] }
  },
  output: [{ output: 'Quotation Q-2026-0042 created: estimated weight 11.775kg, final total 1383.13' }]
});

const phase5Note = sticky(
  '## Phase 5/6 handoff\n' +
    '- Swap "Employee Chat" for the WhatsApp Trigger node; the AI Agent and tool stay the same.\n' +
    '- X-Employee-Phone currently reuses the chat sessionId as a stand-in -- once on WhatsApp, ' +
    "point it at nodeJson(whatsAppTrigger, 'messages.0.from') instead.\n" +
    '- uploaded_file_url is currently typed/pasted by the tester -- Phase 6 should populate it ' +
    'automatically from the inbound WhatsApp media message rather than asking the employee to type a URL.',
  [chatTrigger, quotationAgent],
  { color: 5 }
);

export default workflow('cnc-new-quotation', 'CNC Shop Copilot - New Quotation')
  .add(chatTrigger)
  .to(quotationAgent)
  .add(phase5Note);
