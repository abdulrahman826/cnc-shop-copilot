/**
 * CNC Shop Copilot - Update Profit Margin
 *
 * n8n workflow ID: BtejprykcMBa1vBw
 * URL: https://abdulrahman08.app.n8n.cloud/workflow/BtejprykcMBa1vBw
 * (Supersedes the Phase 4 Chat Trigger draft, archived as MOlUHDyYWTRpcmCv.)
 *
 * Chat-driven (over WhatsApp) update of a Material's profit margin
 * percentage. Same List Materials + PATCH .../rates pattern as
 * update-material-rate.ts, scoped to the profit_margin field.
 *
 * Backend URL is hardcoded to https://cnc-shop-copilot.onrender.com in the
 * List Materials / Update Profit Margin nodes (n8n Cloud doesn't expose OS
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
  output: [{ messages: [{ from: '911234567890', type: 'text', text: { body: 'Set mild steel profit margin to 30 percent' } }] }]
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

const updateProfitMarginTool = tool({
  type: 'n8n-nodes-base.httpRequestTool',
  version: 4.4,
  config: {
    name: 'Update Profit Margin',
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
        profit_margin: fromAi('profit_margin', 'New profit margin percentage for this material, e.g. 25 for 25%', 'number')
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
      promptType: 'define',
      text: expr('{{ $json.messages[0].text.body }}'),
      options: {
        systemMessage:
          "You are the CNC Shop Copilot profit margin assistant. Employees use you to update a material's profit margin percentage over WhatsApp.\n\n" +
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
  [whatsAppTrigger, marginAgent, sendReply],
  { color: 5 }
);

export default workflow('cnc-update-profit-margin', 'CNC Shop Copilot - Update Profit Margin')
  .add(whatsAppTrigger)
  .to(marginAgent)
  .to(sendReply)
  .add(setupNote);
