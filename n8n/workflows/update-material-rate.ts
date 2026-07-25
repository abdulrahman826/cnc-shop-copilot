/**
 * CNC Shop Copilot - Update Material Rate
 *
 * n8n workflow ID: J7KSgYDMluur6wBI
 * URL: https://abdulrahman08.app.n8n.cloud/workflow/J7KSgYDMluur6wBI
 *
 * Chat-driven update of a Material's purchase/selling rate. Resolves the
 * material by name via GET /api/v1/materials, then calls
 * PATCH /api/v1/materials/{id}/rates. The backend automatically records
 * every change in MaterialPriceHistory -- this workflow does not need to.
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
      options: { responseMode: 'streaming', title: 'CNC Shop Copilot', subtitle: 'Update a material rate.' }
    }
  },
  output: [{ chatInput: 'Update mild steel selling rate to 80', sessionId: 'abc-123' }]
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

const updateMaterialRateTool = tool({
  type: 'n8n-nodes-base.httpRequestTool',
  version: 4.4,
  config: {
    name: 'Update Material Rate',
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
        purchase_rate: fromAi(
          'purchase_rate',
          'New purchase rate per kg -- only include if the employee wants to change it',
          'number'
        ),
        selling_rate: fromAi(
          'selling_rate',
          'New selling rate per kg -- only include if the employee wants to change it',
          'number'
        )
      }
    },
    credentials: { httpHeaderAuth: newCredential('CNC Backend API Key') }
  }
});

const rateAgent = node({
  type: '@n8n/n8n-nodes-langchain.agent',
  version: 3.1,
  config: {
    name: 'Material Rate Assistant',
    parameters: {
      promptType: 'auto',
      options: {
        systemMessage:
          "You are the CNC Shop Copilot material rate assistant. Employees use you to update a material's " +
          'purchase rate and/or selling rate.\n\n' +
          'Steps:\n' +
          '1. Ask which material the employee wants to update, if not already stated.\n' +
          '2. Call List Materials to find the material by name and get its numeric id. If no material matches, tell the employee and ask them to confirm the exact name.\n' +
          '3. Ask for the new purchase rate and/or selling rate, whichever the employee wants to change -- never guess a rate.\n' +
          '4. Call Update Material Rate with the resolved material_id and only the field(s) the employee actually wants changed.\n' +
          '5. Confirm back to the employee what changed, including the old and new values if available.\n\n' +
          'Every rate change is automatically recorded in a price history log by the backend -- you do not need to do anything extra for that.'
      }
    },
    subnodes: { model: openAiModel, memory: conversationMemory, tools: [listMaterialsTool, updateMaterialRateTool] }
  },
  output: [{ output: 'Updated Mild Steel: selling rate is now 80.00 (was 75.00).' }]
});

const phase5Note = sticky(
  '## Phase 5 handoff\n' +
    '- Swap "Employee Chat" for the WhatsApp Trigger node; the AI Agent and tools stay the same.\n' +
    '- X-Employee-Phone currently reuses the chat sessionId as a stand-in -- point it at ' +
    "nodeJson(whatsAppTrigger, 'messages.0.from') once on WhatsApp.",
  [chatTrigger, rateAgent],
  { color: 5 }
);

export default workflow('cnc-update-material-rate', 'CNC Shop Copilot - Update Material Rate')
  .add(chatTrigger)
  .to(rateAgent)
  .add(phase5Note);
