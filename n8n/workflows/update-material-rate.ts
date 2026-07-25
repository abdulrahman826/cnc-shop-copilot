/**
 * CNC Shop Copilot - Update Material Rate
 *
 * n8n workflow ID: eHkm2iKXU91OJEsF
 * URL: https://abdulrahman08.app.n8n.cloud/workflow/eHkm2iKXU91OJEsF
 * (Supersedes the Phase 4 Chat Trigger draft, archived as J7KSgYDMluur6wBI.)
 *
 * Chat-driven (over WhatsApp) update of a Material's purchase/selling rate.
 * Resolves the material by name via GET /api/v1/materials, then calls
 * PATCH /api/v1/materials/{id}/rates. The backend automatically records
 * every change in MaterialPriceHistory -- this workflow does not need to.
 *
 * Backend URL is hardcoded to https://cnc-shop-copilot.onrender.com in the
 * List Materials / Update Material Rate nodes (n8n Cloud doesn't expose OS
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
  output: [{ messages: [{ from: '911234567890', type: 'text', text: { body: 'Update mild steel selling rate to 80' } }] }]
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

const listMaterialsTool = tool({
  type: 'n8n-nodes-base.httpRequestTool',
  version: 4.4,
  config: {
    name: 'List Materials',
    parameters: {
      method: 'GET',
      // Hardcoded (n8n Cloud has no OS env vars) -- update if redeployed.
      url: 'https://cnc-shop-copilot.onrender.com/api/v1/materials',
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

const updateMaterialRateTool = tool({
  type: 'n8n-nodes-base.httpRequestTool',
  version: 4.4,
  config: {
    name: 'Update Material Rate',
    parameters: {
      method: 'PATCH',
      url: expr(
        "https://cnc-shop-copilot.onrender.com/api/v1/materials/{{ $fromAI('material_id', 'Numeric ID of the material to update, resolved via the List Materials tool', 'number') }}/rates"
      ),
      authentication: 'genericCredentialType',
      genericAuthType: 'httpHeaderAuth',
      sendHeaders: true,
      specifyHeaders: 'keypair',
      headerParameters: {
        parameters: [{ name: 'X-Employee-Phone', value: expr("{{ $('WhatsApp Trigger').item.json.messages[0].from }}") }]
      },
      sendBody: true,
      contentType: 'json',
      specifyBody: 'json',
      jsonBody: {
        purchase_rate: fromAi('purchase_rate', 'New purchase rate per kg -- only include if the employee wants to change it', 'number'),
        selling_rate: fromAi('selling_rate', 'New selling rate per kg -- only include if the employee wants to change it', 'number')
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
      promptType: 'define',
      text: expr('{{ $json.messages[0].text.body }}'),
      options: {
        systemMessage:
          "You are the CNC Shop Copilot material rate assistant. Employees use you to update a material's " +
          'purchase rate and/or selling rate over WhatsApp.\n\n' +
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
  [whatsAppTrigger, rateAgent, sendReply],
  { color: 5 }
);

export default workflow('cnc-update-material-rate', 'CNC Shop Copilot - Update Material Rate')
  .add(whatsAppTrigger)
  .to(rateAgent)
  .to(sendReply)
  .add(setupNote);
