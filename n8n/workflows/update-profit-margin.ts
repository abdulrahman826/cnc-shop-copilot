/**
 * CNC Shop Copilot - Update Profit Margin
 *
 * n8n workflow ID: MOlUHDyYWTRpcmCv
 * URL: https://abdulrahman08.app.n8n.cloud/workflow/MOlUHDyYWTRpcmCv
 *
 * Chat-driven update of a Material's profit margin percentage. Same
 * List Materials + PATCH .../rates pattern as update-material-rate.ts,
 * scoped to the profit_margin field.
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
      options: { responseMode: 'streaming', title: 'CNC Shop Copilot', subtitle: 'Update a material profit margin.' }
    }
  },
  output: [{ chatInput: 'Set mild steel profit margin to 30 percent', sessionId: 'abc-123' }]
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

const listMaterialsTool = tool({
  type: 'n8n-nodes-base.httpRequestTool',
  version: 4.4,
  config: {
    name: 'List Materials',
    parameters: {
      method: 'GET',
      url: expr('{{ $env.FASTAPI_BASE_URL }}/api/v1/materials'),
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
      }
    },
    credentials: { httpHeaderAuth: newCredential('CNC Backend API Key') }
  }
});

const updateProfitMarginTool = tool({
  type: 'n8n-nodes-base.httpRequestTool',
  version: 4.4,
  config: {
    name: 'Update Profit Margin',
    parameters: {
      method: 'PATCH',
      url: expr(
        "{{ $env.FASTAPI_BASE_URL }}/api/v1/materials/{{ $fromAI('material_id', 'Numeric ID of the material to update, resolved via the List Materials tool', 'number') }}/rates"
      ),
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
        profit_margin: fromAi(
          'profit_margin',
          'New profit margin percentage for this material, e.g. 25 for 25%',
          'number'
        )
      }
    },
    credentials: { httpHeaderAuth: newCredential('CNC Backend API Key') }
  }
});

const marginAgent = node({
  type: '@n8n/n8n-nodes-langchain.agent',
  version: 3.1,
  config: {
    name: 'Profit Margin Assistant',
    parameters: {
      promptType: 'auto',
      options: {
        systemMessage:
          "You are the CNC Shop Copilot profit margin assistant. Employees use you to update a material's profit margin percentage.\n\n" +
          'Steps:\n' +
          '1. Ask which material the employee wants to update, if not already stated.\n' +
          '2. Call List Materials to find the material by name and get its numeric id. If no material matches, tell the employee and ask them to confirm the exact name.\n' +
          '3. Ask for the new profit margin percentage -- never guess a number.\n' +
          '4. Call Update Profit Margin with the resolved material_id and the new percentage.\n' +
          '5. Confirm back to the employee what changed, including the old and new margin if available.\n\n' +
          'Every margin change is automatically recorded in a price history log by the backend -- you do not need to do anything extra for that.'
      }
    },
    subnodes: { model: openAiModel, memory: conversationMemory, tools: [listMaterialsTool, updateProfitMarginTool] }
  },
  output: [{ output: 'Updated Mild Steel: profit margin is now 30% (was 25%).' }]
});

const phase5Note = sticky(
  '## Phase 5 handoff\n' +
    '- Swap "Employee Chat" for the WhatsApp Trigger node; the AI Agent and tools stay the same.\n' +
    '- X-Employee-Phone currently reuses the chat sessionId as a stand-in -- point it at ' +
    "nodeJson(whatsAppTrigger, 'messages.0.from') once on WhatsApp.",
  [chatTrigger, marginAgent],
  { color: 5 }
);

export default workflow('cnc-update-profit-margin', 'CNC Shop Copilot - Update Profit Margin')
  .add(chatTrigger)
  .to(marginAgent)
  .add(phase5Note);
