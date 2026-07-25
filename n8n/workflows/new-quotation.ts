/**
 * CNC Shop Copilot - New Quotation
 *
 * n8n workflow ID: A7DIH82YAxLJRmFQ
 * URL: https://abdulrahman08.app.n8n.cloud/workflow/A7DIH82YAxLJRmFQ
 * (Supersedes the Phase 4 Chat Trigger draft, archived as ekwBw288FT0LYcUp.)
 *
 * An AI-Agent-driven WhatsApp conversation that collects Customer Name,
 * Material, Thickness, Overall Length, Overall Width, and Quantity from the
 * employee, then calls FastAPI's POST /api/v1/quotations, which performs all
 * weight and cost calculation deterministically -- the agent never guesses a
 * dimension or computes a total itself.
 *
 * Media handling: if the incoming WhatsApp message carries an image or
 * document, the workflow downloads it from WhatsApp's Media API and
 * re-uploads it to Supabase Storage, then injects the resulting public URL
 * into the conversation as a system note -- the employee never has to type
 * a URL, and the agent extracts it from context when calling the tool.
 *
 * Requires (configure in n8n before activating):
 * - Backend URL is hardcoded to https://cnc-shop-copilot.onrender.com
 *   (n8n Cloud doesn't expose OS environment variables to users, so
 *   $env.FASTAPI_BASE_URL isn't usable here -- update the Create Quotation
 *   node's url if the backend is ever redeployed elsewhere)
 * - Environment variables SUPABASE_URL, SUPABASE_STORAGE_BUCKET (bucket
 *   must exist and be public) -- still needed for the Supabase Storage
 *   upload step, not yet configured
 * - Credential "WhatsApp Business Cloud" (whatsAppTriggerApi + whatsAppApi)
 * - Credential "Supabase Storage" (httpBearerAuth, service role key)
 * - Credential "OpenAI" (openAiApi)
 * - Credential "CNC Backend API Key" (httpHeaderAuth) -- header name
 *   X-API-Key, value matching the backend's INTERNAL_API_KEY
 * - Send WhatsApp Reply's phoneNumberId placeholder filled in with your
 *   WhatsApp Business phone number ID
 *
 * Known unverified assumption (see in-workflow sticky note): Download Media
 * assumes the whatsAppApi credential can be reused via
 * `authentication: 'predefinedCredentialType'` on a plain HTTP Request node
 * to fetch WhatsApp's temporary media URL. This couldn't be tested live (no
 * WhatsApp Business Account connected in this environment) -- verify against
 * your real app, and fall back to a genericCredentialType/httpBearerAuth
 * HTTP Request with the same access token if it doesn't work.
 */

import {
  workflow,
  node,
  trigger,
  sticky,
  newCredential,
  placeholder,
  languageModel,
  memory,
  tool,
  ifElse,
  fromAi,
  nodeJson,
  expr
} from '@n8n/workflow-sdk';

const whatsAppTrigger = trigger({
  type: 'n8n-nodes-base.whatsAppTrigger',
  version: 1,
  config: {
    name: 'WhatsApp Trigger',
    parameters: { updates: ['messages'] },
    credentials: { whatsAppTriggerApi: newCredential('WhatsApp Business Cloud') }
  },
  output: [
    {
      messages: [
        {
          from: '911234567890',
          type: 'text',
          text: { body: 'I need a quote for a new job' }
        }
      ]
    }
  ]
});

const hasMedia = ifElse({
  version: 2.3,
  config: {
    name: 'Has Media?',
    parameters: {
      conditions: {
        options: { caseSensitive: true, leftValue: '', typeValidation: 'strict' },
        combinator: 'or',
        conditions: [
          {
            leftValue: expr('{{ $json.messages[0].type }}'),
            operator: { type: 'string', operation: 'equals' },
            rightValue: 'image'
          },
          {
            leftValue: expr('{{ $json.messages[0].type }}'),
            operator: { type: 'string', operation: 'equals' },
            rightValue: 'document'
          }
        ]
      }
    }
  }
});

const extractMediaId = node({
  type: 'n8n-nodes-base.set',
  version: 3.4,
  config: {
    name: 'Extract Media ID',
    parameters: {
      mode: 'manual',
      assignments: {
        assignments: [
          {
            id: 'media-id',
            name: 'mediaId',
            type: 'string',
            value: expr(
              "{{ $('WhatsApp Trigger').item.json.messages[0].image?.id ?? $('WhatsApp Trigger').item.json.messages[0].document?.id }}"
            )
          },
          {
            id: 'media-filename',
            name: 'mediaFilename',
            type: 'string',
            value: expr(
              "{{ $('WhatsApp Trigger').item.json.messages[0].document?.filename ?? 'upload.jpg' }}"
            )
          }
        ]
      }
    }
  },
  output: [{ mediaId: 'wamid.abc123', mediaFilename: 'bracket-design.dxf' }]
});

const getMediaUrl = node({
  type: 'n8n-nodes-base.whatsApp',
  version: 1.1,
  config: {
    name: 'Get Media URL',
    parameters: {
      resource: 'media',
      operation: 'mediaUrlGet',
      mediaGetId: expr("{{ $('Extract Media ID').item.json.mediaId }}")
    },
    credentials: { whatsAppApi: newCredential('WhatsApp Business Cloud') }
  },
  output: [{ url: 'https://lookaside.fbsbx.com/whatsapp_business/temp/abc', mime_type: 'application/dxf' }]
});

const downloadMedia = node({
  type: 'n8n-nodes-base.httpRequest',
  version: 4.4,
  config: {
    name: 'Download Media',
    parameters: {
      method: 'GET',
      url: expr('{{ $json.url }}'),
      authentication: 'predefinedCredentialType',
      nodeCredentialType: 'whatsAppApi',
      options: { response: { response: { responseFormat: 'file', outputPropertyName: 'data' } } }
    },
    credentials: { whatsAppApi: newCredential('WhatsApp Business Cloud') }
  },
  output: [{}]
});

const uploadToSupabase = node({
  type: 'n8n-nodes-base.httpRequest',
  version: 4.4,
  config: {
    name: 'Upload to Supabase Storage',
    parameters: {
      method: 'POST',
      url: expr(
        "{{ $env.SUPABASE_URL }}/storage/v1/object/{{ $env.SUPABASE_STORAGE_BUCKET }}/{{ $('Extract Media ID').item.json.mediaId }}-{{ $('Extract Media ID').item.json.mediaFilename }}"
      ),
      authentication: 'genericCredentialType',
      genericAuthType: 'httpBearerAuth',
      sendBody: true,
      contentType: 'binaryData',
      inputDataFieldName: 'data'
    },
    credentials: { httpBearerAuth: newCredential('Supabase Storage') }
  },
  output: [{ Key: 'design-uploads/wamid.abc123-bracket-design.dxf' }]
});

const buildAgentInputWithFile = node({
  type: 'n8n-nodes-base.set',
  version: 3.4,
  config: {
    name: 'Build Agent Input (With File)',
    parameters: {
      mode: 'manual',
      assignments: {
        assignments: [
          {
            id: 'agent-input',
            name: 'agentInput',
            type: 'string',
            value: expr(
              "{{ $('WhatsApp Trigger').item.json.messages[0].text?.body ?? '' }}\n" +
                '[System note: the employee just uploaded a design file. uploaded_file_url = ' +
                "{{ $env.SUPABASE_URL }}/storage/v1/object/public/{{ $env.SUPABASE_STORAGE_BUCKET }}/{{ $('Extract Media ID').item.json.mediaId }}-{{ $('Extract Media ID').item.json.mediaFilename }} ]"
            )
          }
        ]
      }
    }
  },
  output: [{ agentInput: 'Here is my design [System note: uploaded_file_url = https://.../bracket.dxf ]' }]
});

const buildAgentInputNoFile = node({
  type: 'n8n-nodes-base.set',
  version: 3.4,
  config: {
    name: 'Build Agent Input (No File)',
    parameters: {
      mode: 'manual',
      assignments: {
        assignments: [
          {
            id: 'agent-input',
            name: 'agentInput',
            type: 'string',
            value: expr('{{ $json.messages[0].text.body }}')
          }
        ]
      }
    }
  },
  output: [{ agentInput: 'I need a quote for a new job' }]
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
    parameters: {
      sessionIdType: 'customKey',
      sessionKey: nodeJson(whatsAppTrigger, 'messages.0.from'),
      contextWindowLength: 20
    }
  }
});

const createQuotationTool = tool({
  type: 'n8n-nodes-base.httpRequestTool',
  version: 4.4,
  config: {
    name: 'Create Quotation',
    parameters: {
      method: 'POST',
      // n8n Cloud doesn't expose OS environment variables to users (that's a
      // self-hosted-only feature) -- hardcoded to the deployed Render URL,
      // which is stable and not a secret. Update here if the backend is
      // ever redeployed elsewhere.
      url: 'https://cnc-shop-copilot.onrender.com/api/v1/quotations',
      authentication: 'genericCredentialType',
      genericAuthType: 'httpHeaderAuth',
      sendHeaders: true,
      specifyHeaders: 'keypair',
      headerParameters: {
        parameters: [
          { name: 'X-Employee-Phone', value: expr("{{ $('WhatsApp Trigger').item.json.messages[0].from }}") }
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
              'URL of the uploaded design file. This is usually already present as a system note in the conversation once the employee has sent their file -- extract it from there rather than asking the employee to type a URL.',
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
      promptType: 'define',
      text: expr('{{ $json.agentInput }}'),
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
          '- Their uploaded design file (ask them to send it as a WhatsApp attachment if they have not yet)\n\n' +
          "The uploaded file's URL will appear automatically as a system note in the conversation once the employee sends it as a WhatsApp attachment -- never ask them to type a URL.\n\n" +
          'Once you have ALL of these values, call the Create Quotation tool exactly once with the complete data -- never call it with partial information. ' +
          'After the tool returns, reply with the quotation number, estimated weight, and final total in a clear, friendly message suitable for WhatsApp. ' +
          "If the tool returns an error (for example an unknown material, or no laser cutting rate configured yet for the chosen method), explain the problem plainly and ask the employee how they'd like to proceed. " +
          'Never perform any weight or cost calculation yourself -- the tool is the only source of those numbers.'
      }
    },
    subnodes: { model: openAiModel, memory: conversationMemory, tools: [createQuotationTool] }
  },
  output: [{ output: 'Quotation Q-2026-0042 created: estimated weight 11.775kg, final total 1383.13' }]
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
    '- Credentials: "WhatsApp Business Cloud" (whatsAppTriggerApi for the trigger, whatsAppApi for ' +
    'Get Media URL / Download Media / Send WhatsApp Reply), "Supabase Storage" (httpBearerAuth, service role key), ' +
    '"OpenAI", "CNC Backend API Key".\n' +
    '- Env vars: FASTAPI_BASE_URL, SUPABASE_URL, SUPABASE_STORAGE_BUCKET (must already exist and be public, ' +
    'or the public URL built in Build Agent Input (With File) will not resolve).\n' +
    "- Fill in Send WhatsApp Reply's phoneNumberId placeholder with your Business phone number ID.\n" +
    '- Download Media assumes the whatsAppApi credential can be reused via predefinedCredentialType on a plain ' +
    'HTTP Request node to fetch the temporary media URL -- verify this works against your real WhatsApp app; ' +
    'if not, replace it with an HTTP Request using genericCredentialType/httpBearerAuth and the same access token.',
  [whatsAppTrigger, hasMedia, extractMediaId, getMediaUrl, downloadMedia, uploadToSupabase],
  { color: 5 }
);

export default workflow('cnc-new-quotation', 'CNC Shop Copilot - New Quotation')
  .add(whatsAppTrigger)
  .to(
    hasMedia
      .onTrue(
        extractMediaId
          .to(getMediaUrl)
          .to(downloadMedia)
          .to(uploadToSupabase)
          .to(buildAgentInputWithFile)
          .to(quotationAgent)
      )
      .onFalse(buildAgentInputNoFile.to(quotationAgent))
  )
  .add(quotationAgent)
  .to(sendReply)
  .add(setupNote);
