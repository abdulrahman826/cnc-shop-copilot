// CNC Shop Copilot - Assistant (formula-only, no AI).
// Every WhatsApp message is parsed deterministically (Parse Command, plain
// JS, no LLM) into a command + fields, routed by Switch to one backend
// call, formatted by Format Reply. NEW QUOTATION now derives weight from
// dimensions (see README.md); PRICE/CHARGED are the two-step follow-ups.

import {
  workflow,
  node,
  trigger,
  sticky,
  newCredential,
  ifElse,
  switchCase,
  expr,
} from '@n8n/workflow-sdk';

const whatsAppTrigger = trigger({
  type: 'n8n-nodes-base.whatsAppTrigger',
  version: 1,
  config: {
    name: 'WhatsApp Trigger',
    parameters: { updates: ['messages'] },
    credentials: { whatsAppTriggerApi: newCredential('WhatsApp OAuth account') }
  },
  output: [{ messages: [{ from: '911234567890', type: 'text', text: { body: 'DASHBOARD' } }] }]
});

const isIncomingMessage = node({
  type: 'n8n-nodes-base.filter',
  version: 2.3,
  config: {
    name: 'Is Incoming Message?',
    parameters: {
      conditions: {
        options: { caseSensitive: true, leftValue: '', typeValidation: 'strict' },
        combinator: 'and',
        conditions: [
          { leftValue: expr("{{ $json.messages?.[0]?.from ?? '' }}"), operator: { type: 'string', operation: 'notEmpty' }, rightValue: '' }
        ]
      }
    }
  }
});

// Parses the incoming message (text.body, or the image/document caption if
// media is attached) into { command, args, parseError }. No AI -- plain
// keyword matching + "Label: value" line parsing. See README.md for the
// full command syntax this implements.
const parseCommand = node({
  type: 'n8n-nodes-base.code',
  version: 2,
  config: {
    name: 'Parse Command',
    parameters: {
      mode: 'runOnceForEachItem',
      language: 'javaScript',
      jsCode: `
// ===================================================================
// Conversation-aware command parser (no AI/LLM). See n8n/workflows/README.md
// for the full guided-flow description. Legacy one-line commands (SEARCH,
// UPDATE RATE, EDIT, DUPLICATE, DASHBOARD, GET PDF/DXF/IMAGE, standalone
// ATTACH, and the old one-shot PRICE/CHARGED-by-number syntax) are parsed
// exactly as before and only reachable when no guided conversation is
// active for this employee.
// ===================================================================

// .first() rather than .item: Get Conversation State (a Data Table node with
// alwaysOutputData) now sits between the trigger and this node, and its
// pairedItem preservation is not guaranteed, which would make .item throw an
// "item linking" error. WhatsApp Trigger always emits exactly one item per
// execution (one webhook message), so .first() is equivalent and safe.
const trigger = $('WhatsApp Trigger').first().json;
const message = trigger.messages[0];
const senderPhone = message.from;
const hasMedia = !!(message.image || message.document);
const rawText = hasMedia
  ? (message.image?.caption ?? message.document?.caption ?? '')
  : (message.text?.body ?? '');

const lines = rawText.split('\\n').map(l => l.trim()).filter(l => l.length > 0);
const firstLine = lines[0] || '';
const firstLineUpper = firstLine.toUpperCase();
const trimmedWholeText = rawText.trim();

// Get Conversation State now feeds directly into this node (with
// alwaysOutputData so it never starves this node of input when idle) --
// $json here IS that row, or an empty placeholder item when idle.
// employee_phone truthiness distinguishes a real row from the placeholder.
const stateRow = $json;
const activeState = stateRow && stateRow.employee_phone ? stateRow : null;

function trailingToken(line, keywordLength) {
  const rest = line.slice(keywordLength).trim();
  return rest.length > 0 ? rest.split(/\\s+/)[0] : null;
}

function trailingTokens(line, keywordLength) {
  const rest = line.slice(keywordLength).trim();
  return rest.length > 0 ? rest.split(/\\s+/) : [];
}

const errors = [];

function parseNumber(value, label) {
  if (value === null || value === undefined) return null;
  const cleaned = String(value).replace(/[^0-9.\\-]/g, '');
  const num = parseFloat(cleaned);
  if (Number.isNaN(num)) {
    errors.push(\`"\${label}" must be a number (got "\${value}").\`);
    return null;
  }
  return num;
}

function parseDateField(value, label) {
  if (value === null) return null;
  const match = value.match(/^(\\d{1,2})-(\\d{1,2})-(\\d{4})$/);
  if (!match) {
    errors.push(\`"\${label}" must be in DD-MM-YYYY format (got "\${value}").\`);
    return null;
  }
  const [, day, month, year] = match;
  return \`\${year}-\${month.padStart(2, '0')}-\${day.padStart(2, '0')}\`;
}

// Length/Width accept a bare number (defaults to feet) or a number followed
// by ft/feet/' or in/inch/inches/" -- e.g. "5", "5 ft", "5'", "60 in", "60\\"".
function parseLengthField(value, label) {
  if (value === null) return null;
  const match = value.match(/^(\\d+(?:\\.\\d+)?)\\s*(ft|feet|'|in|inch|inches|")?$/i);
  if (!match) {
    errors.push(\`"\${label}" must be a number, optionally followed by ft/feet or in/inches (got "\${value}").\`);
    return null;
  }
  const unitToken = (match[2] || '').toLowerCase();
  const unit = ['in', 'inch', 'inches', '"'].includes(unitToken) ? 'inches' : 'feet';
  return { value: parseFloat(match[1]), unit };
}

function pickFieldsFromLines(bodyLines) {
  const fields = {};
  for (const line of bodyLines) {
    const sep = line.indexOf(':');
    if (sep === -1) continue;
    const label = line.slice(0, sep).trim().toLowerCase().replace(/[^a-z0-9%]+/g, ' ').trim();
    const value = line.slice(sep + 1).trim();
    if (value.length > 0) fields[label] = value;
  }
  return fields;
}

function pick(fields, aliases) {
  for (const alias of aliases) {
    if (fields[alias] !== undefined) return fields[alias];
  }
  return null;
}

// ---- Guided-flow field order ----
const QUOTATION_FIELDS = ['customer_name', 'material_name', 'length', 'width', 'thickness', 'quantity', 'waste_percent'];
const ESTIMATE_FIELDS = ['material_name', 'length', 'width', 'thickness', 'waste_percent'];

const FIELD_PROMPTS = {
  customer_name: 'Please enter the customer name.',
  material_name: 'Please enter the Material.',
  length: 'Please enter the Length (e.g. 5 ft or 60 in).',
  width: 'Please enter the Width (e.g. 4 ft or 48 in).',
  thickness: 'Please enter the Thickness in mm.',
  quantity: 'Please enter the Quantity.',
  waste_percent: 'Please enter the Waste % (0-100).',
};

function validateAndStoreField(fieldKey, rawValue, answers) {
  const value = (rawValue || '').trim();
  if (fieldKey === 'customer_name') {
    if (!value) { errors.push('Please enter the customer name.'); return false; }
    answers.customer_name = value;
    return true;
  }
  if (fieldKey === 'material_name') {
    if (!value) { errors.push('Please enter the Material.'); return false; }
    answers.material_name = value;
    return true;
  }
  if (fieldKey === 'length' || fieldKey === 'width') {
    const label = fieldKey === 'length' ? 'Length' : 'Width';
    const parsed = parseLengthField(value, label);
    if (parsed === null) return false;
    answers[\`\${fieldKey}_value\`] = parsed.value;
    answers[\`\${fieldKey}_unit\`] = parsed.unit;
    return true;
  }
  if (fieldKey === 'thickness') {
    const num = parseNumber(value, 'Thickness');
    if (num === null) return false;
    if (num <= 0) { errors.push('Thickness must be greater than zero.'); return false; }
    answers.thickness = num;
    return true;
  }
  if (fieldKey === 'quantity') {
    const num = parseNumber(value, 'Quantity');
    if (num === null) return false;
    if (!Number.isInteger(num) || num <= 0) {
      errors.push('Quantity must be a whole number greater than zero.');
      return false;
    }
    answers.quantity = num;
    return true;
  }
  if (fieldKey === 'waste_percent') {
    const num = parseNumber(value, 'Waste%');
    if (num === null) return false;
    if (num < 0 || num >= 100) {
      errors.push('Waste % must be between 0 and 100.');
      return false;
    }
    answers.waste_percent = num;
    return true;
  }
  return false;
}

function nextMissingField(fieldList, answers) {
  for (const key of fieldList) {
    if (key === 'length' && answers.length_value === undefined) return 'length';
    if (key === 'width' && answers.width_value === undefined) return 'width';
    if (key !== 'length' && key !== 'width' && answers[key] === undefined) return key;
  }
  return null;
}

function previousAnsweredField(fieldList, answers) {
  let last = null;
  for (const key of fieldList) {
    const answered = key === 'length' ? answers.length_value !== undefined
      : key === 'width' ? answers.width_value !== undefined
      : answers[key] !== undefined;
    if (answered) last = key; else break;
  }
  return last;
}

function clearField(fieldKey, answers) {
  if (fieldKey === 'length') { delete answers.length_value; delete answers.length_unit; }
  else if (fieldKey === 'width') { delete answers.width_value; delete answers.width_unit; }
  else delete answers[fieldKey];
}

function greeting(mode) {
  return mode === 'estimate' ? "Let's get an estimate.\\n\\n" : "Welcome 👋 Let's create a quotation.\\n\\n";
}

const result = { command: 'unknown', args: {}, parseError: null };

// ---- 0. Media received while a guided flow is waiting for an image ----
if (hasMedia && activeState && activeState.stage === 'awaiting_image') {
  result.command = 'attach_from_conversation';
  result.args = {
    quotationNumber: activeState.quotation_number,
    mediaType: message.image ? 'image' : (message.document ? 'document' : null),
    mediaId: message.image?.id ?? message.document?.id ?? null,
  };
}
// ---- 1. NEW QUOTATION / ESTIMATE always take priority and (re)start a guided flow ----
else if (firstLineUpper.startsWith('NEW QUOTATION') || firstLineUpper.startsWith('ESTIMATE')) {
  const mode = firstLineUpper.startsWith('ESTIMATE') ? 'estimate' : 'quotation';
  const fieldList = mode === 'estimate' ? ESTIMATE_FIELDS : QUOTATION_FIELDS;
  const fields = pickFieldsFromLines(lines.slice(1));
  const answers = {};

  // Power-user shortcut: pasting the old-style multi-line message (keyword +
  // all Label: value lines at once) pre-fills every recognized field, so it
  // skips straight to the round-up buffer question instead of asking each
  // field one at a time -- old muscle memory keeps working, just shortened.
  const prefill = {
    customer_name: pick(fields, ['customer', 'customer name']),
    material_name: pick(fields, ['material']),
    length: pick(fields, ['length']),
    width: pick(fields, ['width']),
    thickness: pick(fields, ['thickness']),
    quantity: pick(fields, ['quantity', 'qty']),
    waste_percent: pick(fields, ['waste%', 'waste %', 'waste']),
  };
  for (const key of fieldList) {
    if (prefill[key] !== null) validateAndStoreField(key, prefill[key], answers);
  }
  // A bad pasted value just leaves that field unfilled -- the guided flow
  // asks for it normally instead of surfacing a paste-time validation error.
  errors.length = 0;

  const missing = nextMissingField(fieldList, answers);
  result.command = 'conversation_save_and_reply';
  result.args = {
    stateAction: 'save',
    newState: {
      employee_phone: senderPhone,
      stage: missing ? 'collecting' : 'awaiting_buffer_choice',
      mode,
      quotation_number: '',
      answers_json: JSON.stringify(answers),
      last_field: missing || '',
    },
    replyText: missing
      ? greeting(mode) + FIELD_PROMPTS[missing]
      : 'Would you like to round up the base cost? (Yes/No)',
  };
}
// ---- 2. Active guided conversation: Back/Cancel/Restart, then treat as an answer ----
else if (activeState) {
  const stage = activeState.stage;
  const mode = activeState.mode;
  const fieldList = mode === 'estimate' ? ESTIMATE_FIELDS : QUOTATION_FIELDS;
  const answers = JSON.parse(activeState.answers_json || '{}');
  const lowerText = trimmedWholeText.toLowerCase();

  if (lowerText === 'cancel') {
    result.command = 'conversation_clear_and_reply';
    result.args = {
      stateAction: 'clear',
      replyText: activeState.quotation_number
        ? \`Cancelled. Note: quotation \${activeState.quotation_number} was already created but not yet priced.\`
        : 'Cancelled.',
    };
  } else if (lowerText === 'restart') {
    const orphanNote = activeState.quotation_number
      ? \`Note: quotation \${activeState.quotation_number} was already created but not yet priced.\\n\\n\`
      : '';
    result.command = 'conversation_save_and_reply';
    result.args = {
      stateAction: 'save',
      newState: {
        employee_phone: senderPhone,
        stage: 'collecting',
        mode,
        quotation_number: '',
        answers_json: '{}',
        last_field: fieldList[0],
      },
      replyText: orphanNote + greeting(mode) + FIELD_PROMPTS[fieldList[0]],
    };
  } else if (lowerText === 'back' && stage === 'collecting') {
    const prev = previousAnsweredField(fieldList, answers);
    if (prev === null) {
      result.command = 'conversation_clear_and_reply';
      result.args = { stateAction: 'clear', replyText: 'Cancelled.' };
    } else {
      clearField(prev, answers);
      result.command = 'conversation_save_and_reply';
      result.args = {
        stateAction: 'save',
        newState: {
          employee_phone: senderPhone,
          stage: 'collecting',
          mode,
          quotation_number: activeState.quotation_number || '',
          answers_json: JSON.stringify(answers),
          last_field: prev,
        },
        replyText: FIELD_PROMPTS[prev],
      };
    }
  } else if (stage === 'collecting') {
    const field = activeState.last_field;
    const ok = validateAndStoreField(field, trimmedWholeText, answers);
    if (!ok) {
      result.command = 'conversation_save_and_reply';
      result.args = {
        stateAction: 'save',
        newState: { ...activeState },
        replyText: errors.join(' '),
      };
    } else {
      const missing = nextMissingField(fieldList, answers);
      result.command = 'conversation_save_and_reply';
      result.args = {
        stateAction: 'save',
        newState: {
          employee_phone: senderPhone,
          stage: missing ? 'collecting' : 'awaiting_buffer_choice',
          mode,
          quotation_number: '',
          answers_json: JSON.stringify(answers),
          last_field: missing || '',
        },
        replyText: missing
          ? FIELD_PROMPTS[missing]
          : 'Would you like to round up the base cost? (Yes/No)',
      };
    }
  } else if (stage === 'awaiting_buffer_choice') {
    if (lowerText === 'yes') {
      result.command = 'conversation_save_and_reply';
      result.args = {
        stateAction: 'save',
        newState: { ...activeState, stage: 'awaiting_buffer_amount' },
        replyText: 'By how much per kg?',
      };
    } else if (lowerText === 'no') {
      result.args = { answers, mode, breakeven_buffer_amount: null };
      result.command = mode === 'estimate' ? 'estimate_from_conversation' : 'create_quotation_from_conversation';
    } else {
      result.command = 'conversation_save_and_reply';
      result.args = { stateAction: 'save', newState: { ...activeState }, replyText: 'Please reply Yes or No. Or type Cancel to exit.' };
    }
  } else if (stage === 'awaiting_buffer_amount') {
    const num = parseNumber(trimmedWholeText, 'amount');
    if (num === null || num <= 0) {
      result.command = 'conversation_save_and_reply';
      result.args = { stateAction: 'save', newState: { ...activeState }, replyText: 'Please enter a positive amount. Or type Cancel to exit.' };
    } else {
      result.args = { answers, mode, breakeven_buffer_amount: num };
      result.command = mode === 'estimate' ? 'estimate_from_conversation' : 'create_quotation_from_conversation';
    }
  } else if (stage === 'awaiting_price') {
    const num = parseNumber(trimmedWholeText, 'Selling Price Per Kg');
    if (num === null || num <= 0) {
      result.command = 'conversation_save_and_reply';
      result.args = { stateAction: 'save', newState: { ...activeState }, replyText: 'Selling price must be a positive number. Or type Cancel to exit.' };
    } else {
      result.args = { quotationNumber: activeState.quotation_number, selling_price_per_kg: num };
      result.command = 'set_price_from_conversation';
    }
  } else if (stage === 'awaiting_charged_choice') {
    if (lowerText === 'same') {
      result.args = { quotationNumber: activeState.quotation_number, actual_amount_charged: null };
      result.command = 'record_charged';
    } else if (lowerText === 'more' || lowerText === 'less') {
      result.command = 'conversation_save_and_reply';
      result.args = {
        stateAction: 'save',
        newState: { ...activeState, stage: 'awaiting_charged_amount' },
        replyText: 'Enter the actual amount charged:',
      };
    } else if (lowerText === 'not yet' || lowerText === 'notyet') {
      result.command = 'conversation_save_and_reply';
      result.args = {
        stateAction: 'save',
        newState: { ...activeState, stage: 'awaiting_image_choice' },
        replyText: 'Would you like to upload the design image?\\nReply Yes or Skip',
      };
    } else {
      result.command = 'conversation_save_and_reply';
      result.args = { stateAction: 'save', newState: { ...activeState }, replyText: 'Please reply Same, More, Less, or Not yet. Or type Cancel to exit.' };
    }
  } else if (stage === 'awaiting_charged_amount') {
    const num = parseNumber(trimmedWholeText, 'amount');
    if (num === null || num <= 0) {
      result.command = 'conversation_save_and_reply';
      result.args = { stateAction: 'save', newState: { ...activeState }, replyText: 'Please enter a positive amount. Or type Cancel to exit.' };
    } else {
      result.args = { quotationNumber: activeState.quotation_number, actual_amount_charged: num };
      result.command = 'record_charged';
    }
  } else if (stage === 'awaiting_image_choice') {
    if (lowerText === 'yes') {
      result.command = 'conversation_save_and_reply';
      result.args = { stateAction: 'save', newState: { ...activeState, stage: 'awaiting_image' }, replyText: 'Send the image now.' };
    } else if (lowerText === 'skip') {
      result.command = 'conversation_clear_and_reply';
      result.args = { stateAction: 'clear', replyText: 'All done! ✅' };
    } else {
      result.command = 'conversation_save_and_reply';
      result.args = { stateAction: 'save', newState: { ...activeState }, replyText: 'Please reply Yes or Skip. Or type Cancel to exit.' };
    }
  } else if (stage === 'awaiting_image') {
    if (lowerText === 'skip') {
      result.command = 'conversation_clear_and_reply';
      result.args = { stateAction: 'clear', replyText: 'All done! ✅' };
    } else {
      result.command = 'conversation_save_and_reply';
      result.args = { stateAction: 'save', newState: { ...activeState }, replyText: 'Please send the image now, or type Skip.' };
    }
  } else {
    result.command = 'conversation_clear_and_reply';
    result.args = { stateAction: 'clear', replyText: "Something went wrong -- let's start over. Type NEW QUOTATION or ESTIMATE." };
  }
}
// ---- 3. Idle: fall back to the existing legacy one-line commands, unchanged ----
else {
  let command = null;
  let inlineArg = null;
  let field = null;
  let priceInline = null;
  let chargedInline = null;

  if (firstLineUpper.startsWith('ATTACH')) {
    command = 'attach';
    inlineArg = trailingToken(firstLine, 6);
  } else if (firstLineUpper.startsWith('UPDATE RATE')) {
    command = 'update_rate';
  } else if (firstLineUpper.startsWith('SEARCH')) {
    command = 'search';
  } else if (firstLineUpper.startsWith('GET PDF')) {
    command = 'get_quotation_field';
    field = 'pdf';
    inlineArg = trailingToken(firstLine, 7);
  } else if (firstLineUpper.startsWith('GET DXF')) {
    command = 'get_quotation_field';
    field = 'dxf';
    inlineArg = trailingToken(firstLine, 7);
  } else if (firstLineUpper.startsWith('GET IMAGE')) {
    command = 'get_quotation_field';
    field = 'image';
    inlineArg = trailingToken(firstLine, 9);
  } else if (firstLineUpper.startsWith('EDIT')) {
    command = 'edit';
    inlineArg = trailingToken(firstLine, 4);
  } else if (firstLineUpper.startsWith('PRICE')) {
    command = 'price';
    const tokens = trailingTokens(firstLine, 5);
    inlineArg = tokens[0] ?? null;
    priceInline = tokens[1] ?? null;
  } else if (firstLineUpper.startsWith('CHARGED')) {
    command = 'charged';
    const tokens = trailingTokens(firstLine, 7);
    inlineArg = tokens[0] ?? null;
    chargedInline = tokens[1] ?? null;
  } else if (firstLineUpper.startsWith('DUPLICATE')) {
    command = 'duplicate';
    inlineArg = trailingToken(firstLine, 9);
  } else if (firstLineUpper.startsWith('DASHBOARD')) {
    command = 'dashboard';
  } else if (firstLineUpper.startsWith('SHEET')) {
    command = 'sheet';
  } else {
    result.command = 'unknown';
    result.parseError =
      "I didn't recognize that command. Try: NEW QUOTATION, ESTIMATE, ATTACH <number>, UPDATE RATE, SEARCH, " +
      "GET PDF/DXF/IMAGE <number>, EDIT <number>, PRICE <number> <price>, CHARGED <number> [amount], " +
      "DUPLICATE <number>, DASHBOARD, or SHEET.";
    return result;
  }

  const fields = pickFieldsFromLines(lines.slice(1));
  const materialName = pick(fields, ['material']);
  const rate = pick(fields, ['rate']);
  const margin = pick(fields, ['margin', 'profit margin']);
  const density = pick(fields, ['density']);
  const customerName = pick(fields, ['customer', 'customer name']);
  const customerPhone = pick(fields, ['phone', 'customer phone', 'phone number']);
  const lengthField = pick(fields, ['length']);
  const widthField = pick(fields, ['width']);
  const thickness = pick(fields, ['thickness']);
  const quantity = pick(fields, ['quantity', 'qty']);
  const wastePercent = pick(fields, ['waste%', 'waste %', 'waste']);
  const originalSheetWeight = pick(fields, ['original sheet weight', 'original weight', 'actual weight']);
  const remarks = pick(fields, ['remarks', 'remark']);
  const dateFrom = pick(fields, ['date from', 'from']);
  const dateTo = pick(fields, ['date to', 'to']);
  const quotationNumberField = pick(fields, ['quotation', 'quotation number']);

  const args = { quotationNumber: inlineArg };

  if (command === 'attach') {
    if (!hasMedia) errors.push('Please attach the design file (image or document) with this command as its caption.');
    if (!inlineArg) errors.push('Please include the quotation number, e.g. "ATTACH Q0007".');
    args.mediaType = message.image ? 'image' : (message.document ? 'document' : null);
    args.mediaId = message.image?.id ?? message.document?.id ?? null;
  } else if (command === 'update_rate') {
    if (!materialName) errors.push('Material name is required (e.g. "Material: Mild Steel").');
    if (rate === null && margin === null && density === null) {
      errors.push('Provide at least a new Rate, Margin, or Density to update.');
    }
    args.material_name = materialName;
    args.rate = parseNumber(rate, 'Rate');
    args.margin = parseNumber(margin, 'Margin');
    args.density = parseNumber(density, 'Density');
  } else if (command === 'search') {
    args.customer_name = customerName;
    args.customer_phone = customerPhone;
    args.quotation_number = quotationNumberField;
    args.material_name = materialName;
    args.date_from = parseDateField(dateFrom, 'Date From');
    args.date_to = parseDateField(dateTo, 'Date To');
  } else if (command === 'get_quotation_field') {
    args.field = field;
    if (!inlineArg) errors.push(\`Please include the quotation number, e.g. "GET \${field.toUpperCase()} Q0007".\`);
  } else if (command === 'edit') {
    if (!inlineArg) errors.push('Please include the quotation number, e.g. "EDIT Q0007".');
    const length = parseLengthField(lengthField, 'Length');
    const width = parseLengthField(widthField, 'Width');

    args.customer_name = customerName;
    args.customer_phone = customerPhone;
    args.material_name = materialName;
    args.length_value = length ? length.value : null;
    args.length_unit = length ? length.unit : null;
    args.width_value = width ? width.value : null;
    args.width_unit = width ? width.unit : null;
    args.thickness = parseNumber(thickness, 'Thickness');
    args.quantity = quantity !== null ? Math.round(parseNumber(quantity, 'Quantity')) : null;
    args.waste_percent = parseNumber(wastePercent, 'Waste%');
    args.original_sheet_weight_manual = parseNumber(originalSheetWeight, 'Original Sheet Weight');
    args.remarks = remarks;
  } else if (command === 'price') {
    if (!inlineArg) errors.push('Please include the quotation number, e.g. "PRICE Q0007 45.5".');
    if (!priceInline) errors.push('Please include the selling price per kg, e.g. "PRICE Q0007 45.5".');
    args.selling_price_per_kg = parseNumber(priceInline, 'Selling Price Per Kg');
  } else if (command === 'charged') {
    if (!inlineArg) errors.push('Please include the quotation number, e.g. "CHARGED Q0007" or "CHARGED Q0007 1200".');
    args.actual_amount_charged = chargedInline !== null ? parseNumber(chargedInline, 'Actual Amount Charged') : null;
  } else if (command === 'duplicate') {
    if (!inlineArg) errors.push('Please include the quotation number, e.g. "DUPLICATE Q0007".');
  }

  result.command = command;
  result.args = args;
  result.parseError = errors.length > 0 ? errors.join(' ') : null;
}

return result;
`.trim()
    }
  }
});

const hasParseError = ifElse({
  version: 2.3,
  config: {
    name: 'Has Parse Error?',
    parameters: {
      conditions: {
        options: { caseSensitive: true, leftValue: '', typeValidation: 'loose' },
        combinator: 'and',
        conditions: [
          { leftValue: expr('{{ $json.parseError }}'), operator: { type: 'string', operation: 'exists' }, rightValue: '' }
        ]
      }
    }
  }
});

const formatErrorReply = node({
  type: 'n8n-nodes-base.set',
  version: 3.4,
  config: {
    name: 'Format Error Reply',
    parameters: {
      mode: 'manual',
      assignments: { assignments: [{ id: 'error-output', name: 'output', type: 'string', value: expr('{{ $json.parseError }}') }] }
    }
  }
});

const routeByCommand = switchCase({
  version: 3.4,
  config: {
    name: 'Route by Command',
    parameters: {
      rules: {
        values: [
          { outputKey: 'attach', conditions: { options: { caseSensitive: true, leftValue: '', typeValidation: 'strict' }, combinator: 'and', conditions: [{ leftValue: expr("{{ $('Parse Command').item.json.command }}"), operator: { type: 'string', operation: 'equals' }, rightValue: 'attach' }] } },
          { outputKey: 'update_rate', conditions: { options: { caseSensitive: true, leftValue: '', typeValidation: 'strict' }, combinator: 'and', conditions: [{ leftValue: expr("{{ $('Parse Command').item.json.command }}"), operator: { type: 'string', operation: 'equals' }, rightValue: 'update_rate' }] } },
          { outputKey: 'search', conditions: { options: { caseSensitive: true, leftValue: '', typeValidation: 'strict' }, combinator: 'and', conditions: [{ leftValue: expr("{{ $('Parse Command').item.json.command }}"), operator: { type: 'string', operation: 'equals' }, rightValue: 'search' }] } },
          { outputKey: 'get_quotation_field', conditions: { options: { caseSensitive: true, leftValue: '', typeValidation: 'strict' }, combinator: 'and', conditions: [{ leftValue: expr("{{ $('Parse Command').item.json.command }}"), operator: { type: 'string', operation: 'equals' }, rightValue: 'get_quotation_field' }] } },
          { outputKey: 'edit', conditions: { options: { caseSensitive: true, leftValue: '', typeValidation: 'strict' }, combinator: 'and', conditions: [{ leftValue: expr("{{ $('Parse Command').item.json.command }}"), operator: { type: 'string', operation: 'equals' }, rightValue: 'edit' }] } },
          { outputKey: 'price', conditions: { options: { caseSensitive: true, leftValue: '', typeValidation: 'strict' }, combinator: 'and', conditions: [{ leftValue: expr("{{ $('Parse Command').item.json.command }}"), operator: { type: 'string', operation: 'equals' }, rightValue: 'price' }] } },
          { outputKey: 'charged', conditions: { options: { caseSensitive: true, leftValue: '', typeValidation: 'strict' }, combinator: 'and', conditions: [{ leftValue: expr("{{ $('Parse Command').item.json.command }}"), operator: { type: 'string', operation: 'equals' }, rightValue: 'charged' }] } },
          { outputKey: 'duplicate', conditions: { options: { caseSensitive: true, leftValue: '', typeValidation: 'strict' }, combinator: 'and', conditions: [{ leftValue: expr("{{ $('Parse Command').item.json.command }}"), operator: { type: 'string', operation: 'equals' }, rightValue: 'duplicate' }] } },
          { outputKey: 'dashboard', conditions: { options: { caseSensitive: true, leftValue: '', typeValidation: 'strict' }, combinator: 'and', conditions: [{ leftValue: expr("{{ $('Parse Command').item.json.command }}"), operator: { type: 'string', operation: 'equals' }, rightValue: 'dashboard' }] } },
          { outputKey: 'create_quotation_from_conversation', conditions: { options: { caseSensitive: true, leftValue: '', typeValidation: 'strict' }, combinator: 'and', conditions: [{ leftValue: expr("{{ $('Parse Command').item.json.command }}"), operator: { type: 'string', operation: 'equals' }, rightValue: 'create_quotation_from_conversation' }] } },
          { outputKey: 'estimate_from_conversation', conditions: { options: { caseSensitive: true, leftValue: '', typeValidation: 'strict' }, combinator: 'and', conditions: [{ leftValue: expr("{{ $('Parse Command').item.json.command }}"), operator: { type: 'string', operation: 'equals' }, rightValue: 'estimate_from_conversation' }] } },
          { outputKey: 'set_price_from_conversation', conditions: { options: { caseSensitive: true, leftValue: '', typeValidation: 'strict' }, combinator: 'and', conditions: [{ leftValue: expr("{{ $('Parse Command').item.json.command }}"), operator: { type: 'string', operation: 'equals' }, rightValue: 'set_price_from_conversation' }] } },
          { outputKey: 'record_charged', conditions: { options: { caseSensitive: true, leftValue: '', typeValidation: 'strict' }, combinator: 'and', conditions: [{ leftValue: expr("{{ $('Parse Command').item.json.command }}"), operator: { type: 'string', operation: 'equals' }, rightValue: 'record_charged' }] } },
          { outputKey: 'attach_from_conversation', conditions: { options: { caseSensitive: true, leftValue: '', typeValidation: 'strict' }, combinator: 'and', conditions: [{ leftValue: expr("{{ $('Parse Command').item.json.command }}"), operator: { type: 'string', operation: 'equals' }, rightValue: 'attach_from_conversation' }] } },
          { outputKey: 'conversation_save_and_reply', conditions: { options: { caseSensitive: true, leftValue: '', typeValidation: 'strict' }, combinator: 'and', conditions: [{ leftValue: expr("{{ $('Parse Command').item.json.command }}"), operator: { type: 'string', operation: 'equals' }, rightValue: 'conversation_save_and_reply' }] } },
          { outputKey: 'conversation_clear_and_reply', conditions: { options: { caseSensitive: true, leftValue: '', typeValidation: 'strict' }, combinator: 'and', conditions: [{ leftValue: expr("{{ $('Parse Command').item.json.command }}"), operator: { type: 'string', operation: 'equals' }, rightValue: 'conversation_clear_and_reply' }] } },
          { outputKey: 'sheet', conditions: { options: { caseSensitive: true, leftValue: '', typeValidation: 'strict' }, combinator: 'and', conditions: [{ leftValue: expr("{{ $('Parse Command').item.json.command }}"), operator: { type: 'string', operation: 'equals' }, rightValue: 'sheet' }] } }
        ]
      },
      options: { fallbackOutput: 'extra', renameFallbackOutput: 'Unknown' }
    }
  }
});

const HEADER_PHONE = { name: 'X-Employee-Phone', value: expr("{{ $('WhatsApp Trigger').item.json.messages[0].from }}") };

const CONVERSATION_STATE_TABLE_ID = '9eX1YiC7AtBP1TpG';

const getConversationState = node({
  type: 'n8n-nodes-base.dataTable',
  version: 1.1,
  config: {
    name: 'Get Conversation State',
    alwaysOutputData: true,
    parameters: {
      resource: 'row',
      operation: 'get',
      dataTableId: { __rl: true, mode: 'id', value: CONVERSATION_STATE_TABLE_ID },
      filters: {
        conditions: [
          { keyName: 'employee_phone', condition: 'eq', keyValue: expr("{{ $json.messages[0].from }}") }
        ]
      },
      returnAll: true
    }
  }
});

const saveConversationState = node({
  type: 'n8n-nodes-base.dataTable',
  version: 1.1,
  config: {
    name: 'Save Conversation State',
    parameters: {
      resource: 'row',
      operation: 'upsert',
      dataTableId: { __rl: true, mode: 'id', value: CONVERSATION_STATE_TABLE_ID },
      filters: {
        conditions: [
          { keyName: 'employee_phone', condition: 'eq', keyValue: expr("{{ $('WhatsApp Trigger').item.json.messages[0].from }}") }
        ]
      },
      columns: {
        mappingMode: 'defineBelow',
        value: {
          employee_phone: expr("{{ $('Parse Command').item.json.args.newState.employee_phone }}"),
          stage: expr("{{ $('Parse Command').item.json.args.newState.stage }}"),
          mode: expr("{{ $('Parse Command').item.json.args.newState.mode }}"),
          quotation_number: expr("{{ $('Parse Command').item.json.args.newState.quotation_number }}"),
          answers_json: expr("{{ $('Parse Command').item.json.args.newState.answers_json }}"),
          last_field: expr("{{ $('Parse Command').item.json.args.newState.last_field }}")
        }
      }
    }
  }
});

const clearConversationState = node({
  type: 'n8n-nodes-base.dataTable',
  version: 1.1,
  config: {
    name: 'Clear Conversation State',
    parameters: {
      resource: 'row',
      operation: 'deleteRows',
      dataTableId: { __rl: true, mode: 'id', value: CONVERSATION_STATE_TABLE_ID },
      filters: {
        conditions: [
          { keyName: 'employee_phone', condition: 'eq', keyValue: expr("{{ $('WhatsApp Trigger').item.json.messages[0].from }}") }
        ]
      }
    }
  }
});

// Structurally identical to Clear Conversation State, but a separate node
// object on purpose: case 13 (attach_from_conversation) routes its output
// into the media pipeline (Extract Media ID) while cases 10/15 route theirs
// into Format Reply. n8n broadcasts a node's output down EVERY outgoing
// connection it has, so reusing one node for both targets would fire the
// media pipeline on every Cancel/Restart and every successful ESTIMATE.
// Same reason as Set Selling Price (Conversation) / Record Actual Amount
// (Conversation) existing as duplicates of their non-conversation twins.
const clearConversationStateForAttach = node({
  type: 'n8n-nodes-base.dataTable',
  version: 1.1,
  config: {
    name: 'Clear Conversation State (Attach)',
    parameters: {
      resource: 'row',
      operation: 'deleteRows',
      dataTableId: { __rl: true, mode: 'id', value: CONVERSATION_STATE_TABLE_ID },
      filters: {
        conditions: [
          { keyName: 'employee_phone', condition: 'eq', keyValue: expr("{{ $('WhatsApp Trigger').item.json.messages[0].from }}") }
        ]
      }
    }
  }
});

const createQuotationFromConversation = node({
  type: 'n8n-nodes-base.httpRequest',
  version: 4.4,
  config: {
    name: 'Create Quotation From Conversation',
    parameters: {
      method: 'POST',
      url: 'https://cnc-shop-copilot.onrender.com/api/v1/quotations',
      authentication: 'genericCredentialType',
      genericAuthType: 'httpHeaderAuth',
      sendHeaders: true,
      specifyHeaders: 'keypair',
      headerParameters: { parameters: [HEADER_PHONE] },
      sendBody: true,
      contentType: 'json',
      specifyBody: 'json',
      jsonBody: {
        customer_name: expr("{{ $('Parse Command').item.json.args.answers.customer_name }}"),
        material_name: expr("{{ $('Parse Command').item.json.args.answers.material_name }}"),
        length_value: expr("{{ $('Parse Command').item.json.args.answers.length_value }}"),
        length_unit: expr("{{ $('Parse Command').item.json.args.answers.length_unit }}"),
        width_value: expr("{{ $('Parse Command').item.json.args.answers.width_value }}"),
        width_unit: expr("{{ $('Parse Command').item.json.args.answers.width_unit }}"),
        thickness: expr("{{ $('Parse Command').item.json.args.answers.thickness }}"),
        quantity: expr("{{ $('Parse Command').item.json.args.answers.quantity }}"),
        waste_percent: expr("{{ $('Parse Command').item.json.args.answers.waste_percent }}"),
        breakeven_buffer_amount: expr("{{ $('Parse Command').item.json.args.breakeven_buffer_amount }}")
      },
      options: { response: { response: { neverError: true } } }
    },
    credentials: { httpHeaderAuth: newCredential('Header Auth account') }
  }
});

const estimateQuotation = node({
  type: 'n8n-nodes-base.httpRequest',
  version: 4.4,
  config: {
    name: 'Estimate Quotation',
    parameters: {
      method: 'POST',
      url: 'https://cnc-shop-copilot.onrender.com/api/v1/quotations/estimate',
      authentication: 'genericCredentialType',
      genericAuthType: 'httpHeaderAuth',
      sendHeaders: true,
      specifyHeaders: 'keypair',
      headerParameters: { parameters: [HEADER_PHONE] },
      sendBody: true,
      contentType: 'json',
      specifyBody: 'json',
      jsonBody: {
        material_name: expr("{{ $('Parse Command').item.json.args.answers.material_name }}"),
        length_value: expr("{{ $('Parse Command').item.json.args.answers.length_value }}"),
        length_unit: expr("{{ $('Parse Command').item.json.args.answers.length_unit }}"),
        width_value: expr("{{ $('Parse Command').item.json.args.answers.width_value }}"),
        width_unit: expr("{{ $('Parse Command').item.json.args.answers.width_unit }}"),
        thickness: expr("{{ $('Parse Command').item.json.args.answers.thickness }}"),
        waste_percent: expr("{{ $('Parse Command').item.json.args.answers.waste_percent }}"),
        breakeven_buffer_amount: expr("{{ $('Parse Command').item.json.args.breakeven_buffer_amount }}")
      },
      options: { response: { response: { neverError: true } } }
    },
    credentials: { httpHeaderAuth: newCredential('Header Auth account') }
  }
});

const quotationCreatedOk = ifElse({
  version: 2.3,
  config: {
    name: 'Quotation Created OK?',
    parameters: {
      conditions: {
        options: { caseSensitive: true, leftValue: '', typeValidation: 'loose' },
        combinator: 'and',
        conditions: [
          { leftValue: expr('{{ $json.quotation_number }}'), operator: { type: 'string', operation: 'exists' }, rightValue: '' }
        ]
      }
    }
  }
});

const estimateOk = ifElse({
  version: 2.3,
  config: {
    name: 'Estimate OK?',
    parameters: {
      conditions: {
        options: { caseSensitive: true, leftValue: '', typeValidation: 'loose' },
        combinator: 'and',
        conditions: [
          { leftValue: expr('{{ $json.effective_weight }}'), operator: { type: 'string', operation: 'exists' }, rightValue: '' }
        ]
      }
    }
  }
});

const saveStateAfterQuotationCreated = node({
  type: 'n8n-nodes-base.dataTable',
  version: 1.1,
  config: {
    name: 'Save State After Quotation Created',
    parameters: {
      resource: 'row',
      operation: 'upsert',
      dataTableId: { __rl: true, mode: 'id', value: CONVERSATION_STATE_TABLE_ID },
      filters: {
        conditions: [
          { keyName: 'employee_phone', condition: 'eq', keyValue: expr("{{ $('WhatsApp Trigger').item.json.messages[0].from }}") }
        ]
      },
      columns: {
        mappingMode: 'defineBelow',
        value: {
          employee_phone: expr("{{ $('WhatsApp Trigger').item.json.messages[0].from }}"),
          stage: 'awaiting_price',
          mode: 'quotation',
          quotation_number: expr("{{ $json.quotation_number }}"),
          answers_json: expr("{{ JSON.stringify($('Parse Command').item.json.args.answers) }}"),
          last_field: ''
        }
      }
    }
  }
});

const saveStateAfterMaterialNotFound = node({
  type: 'n8n-nodes-base.dataTable',
  version: 1.1,
  config: {
    name: 'Save State After Material Not Found',
    parameters: {
      resource: 'row',
      operation: 'upsert',
      dataTableId: { __rl: true, mode: 'id', value: CONVERSATION_STATE_TABLE_ID },
      filters: {
        conditions: [
          { keyName: 'employee_phone', condition: 'eq', keyValue: expr("{{ $('WhatsApp Trigger').item.json.messages[0].from }}") }
        ]
      },
      columns: {
        mappingMode: 'defineBelow',
        value: {
          employee_phone: expr("{{ $('WhatsApp Trigger').item.json.messages[0].from }}"),
          stage: 'collecting',
          mode: expr("{{ $('Parse Command').item.json.args.mode }}"),
          quotation_number: '',
          answers_json: expr("{{ (() => { const a = { ...$('Parse Command').item.json.args.answers }; delete a.material_name; return JSON.stringify(a); })() }}"),
          last_field: 'material_name'
        }
      }
    }
  }
});

const saveStateAfterPrice = node({
  type: 'n8n-nodes-base.dataTable',
  version: 1.1,
  config: {
    name: 'Save State After Price',
    parameters: {
      resource: 'row',
      operation: 'upsert',
      dataTableId: { __rl: true, mode: 'id', value: CONVERSATION_STATE_TABLE_ID },
      filters: {
        conditions: [
          { keyName: 'employee_phone', condition: 'eq', keyValue: expr("{{ $('WhatsApp Trigger').item.json.messages[0].from }}") }
        ]
      },
      columns: {
        mappingMode: 'defineBelow',
        value: {
          employee_phone: expr("{{ $('WhatsApp Trigger').item.json.messages[0].from }}"),
          stage: 'awaiting_charged_choice',
          mode: 'quotation',
          quotation_number: expr("{{ $json.quotation_number }}"),
          answers_json: '{}',
          last_field: ''
        }
      }
    }
  }
});

const saveStateAfterCharged = node({
  type: 'n8n-nodes-base.dataTable',
  version: 1.1,
  config: {
    name: 'Save State After Charged',
    parameters: {
      resource: 'row',
      operation: 'upsert',
      dataTableId: { __rl: true, mode: 'id', value: CONVERSATION_STATE_TABLE_ID },
      filters: {
        conditions: [
          { keyName: 'employee_phone', condition: 'eq', keyValue: expr("{{ $('WhatsApp Trigger').item.json.messages[0].from }}") }
        ]
      },
      columns: {
        mappingMode: 'defineBelow',
        value: {
          employee_phone: expr("{{ $('WhatsApp Trigger').item.json.messages[0].from }}"),
          stage: 'awaiting_image_choice',
          mode: 'quotation',
          quotation_number: expr("{{ $json.quotation_number }}"),
          answers_json: '{}',
          last_field: ''
        }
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
          { id: 'media-id', name: 'mediaId', type: 'string', value: expr("{{ $('Parse Command').item.json.args.mediaId }}") },
          { id: 'quotation-number', name: 'quotationNumber', type: 'string', value: expr("{{ $('Parse Command').item.json.args.quotationNumber }}") },
          { id: 'media-filename', name: 'mediaFilename', type: 'string', value: expr("{{ $('Parse Command').item.json.args.mediaType === 'image' ? 'image.jpg' : 'design.dxf' }}") }
        ]
      }
    }
  }
});

const getMediaUrl = node({
  type: 'n8n-nodes-base.whatsApp',
  version: 1.1,
  config: {
    name: 'Get Media URL',
    parameters: { resource: 'media', operation: 'mediaUrlGet', mediaGetId: expr("{{ $('Extract Media ID').item.json.mediaId }}") },
    credentials: { whatsAppApi: newCredential('WhatsApp account') }
  }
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
    credentials: { whatsAppApi: newCredential('WhatsApp account') }
  }
});

const uploadToSupabaseStorage = node({
  type: 'n8n-nodes-base.httpRequest',
  version: 4.4,
  config: {
    name: 'Upload to Supabase Storage',
    parameters: {
      method: 'POST',
      // Hardcoded (n8n Cloud has no OS env vars) -- update if the Supabase project changes.
      // New "quotations" bucket (folder-per-quotation), separate from the old flat "design-uploads" bucket.
      url: expr(
        "https://zqjvysgidjvdyvxgpfxy.supabase.co/storage/v1/object/quotations/Quotations/{{ $('Extract Media ID').item.json.quotationNumber }}/{{ $('Extract Media ID').item.json.mediaFilename }}"
      ),
      authentication: 'genericCredentialType',
      genericAuthType: 'httpBearerAuth',
      // Supabase Storage requires this in addition to the Authorization: Bearer
      // header the credential adds -- paste the same Supabase secret key into
      // this field directly in n8n (never commit the real value here).
      sendHeaders: true,
      specifyHeaders: 'keypair',
      headerParameters: { parameters: [{ name: 'apikey', value: '' }] },
      sendBody: true,
      contentType: 'binaryData',
      inputDataFieldName: 'data'
    },
    credentials: { httpBearerAuth: newCredential('Supabase Storage') }
  }
});

const attachFiles = node({
  type: 'n8n-nodes-base.httpRequest',
  version: 4.4,
  config: {
    name: 'Attach Files',
    parameters: {
      method: 'PATCH',
      url: expr("=https://cnc-shop-copilot.onrender.com/api/v1/quotations/{{ $('Extract Media ID').item.json.quotationNumber }}/files"),
      authentication: 'genericCredentialType',
      genericAuthType: 'httpHeaderAuth',
      sendHeaders: true,
      specifyHeaders: 'keypair',
      headerParameters: { parameters: [HEADER_PHONE] },
      sendBody: true,
      contentType: 'json',
      specifyBody: 'json',
      jsonBody: {
        design_file_url: expr(
          "{{ $('Parse Command').item.json.args.mediaType === 'document' ? 'https://zqjvysgidjvdyvxgpfxy.supabase.co/storage/v1/object/public/quotations/Quotations/' + $('Extract Media ID').item.json.quotationNumber + '/' + $('Extract Media ID').item.json.mediaFilename : null }}"
        ),
        image_url: expr(
          "{{ $('Parse Command').item.json.args.mediaType === 'image' ? 'https://zqjvysgidjvdyvxgpfxy.supabase.co/storage/v1/object/public/quotations/Quotations/' + $('Extract Media ID').item.json.quotationNumber + '/' + $('Extract Media ID').item.json.mediaFilename : null }}"
        )
      }
    },
    credentials: { httpHeaderAuth: newCredential('Header Auth account') }
  }
});

const updateMaterialRateByName = node({
  type: 'n8n-nodes-base.httpRequest',
  version: 4.4,
  config: {
    name: 'Update Material Rate By Name',
    parameters: {
      method: 'PATCH',
      url: expr("=https://cnc-shop-copilot.onrender.com/api/v1/materials/by-name/{{ $('Parse Command').item.json.args.material_name }}/rates"),
      authentication: 'genericCredentialType',
      genericAuthType: 'httpHeaderAuth',
      sendHeaders: true,
      specifyHeaders: 'keypair',
      headerParameters: { parameters: [HEADER_PHONE] },
      sendBody: true,
      contentType: 'json',
      specifyBody: 'json',
      jsonBody: {
        density: expr("{{ $('Parse Command').item.json.args.density }}"),
        purchase_rate: expr("{{ $('Parse Command').item.json.args.rate }}"),
        profit_margin: expr("{{ $('Parse Command').item.json.args.margin }}")
      }
    },
    credentials: { httpHeaderAuth: newCredential('Header Auth account') }
  }
});

const searchQuotations = node({
  type: 'n8n-nodes-base.httpRequest',
  version: 4.4,
  config: {
    name: 'Search Quotations',
    parameters: {
      method: 'GET',
      url: 'https://cnc-shop-copilot.onrender.com/api/v1/quotations',
      authentication: 'genericCredentialType',
      genericAuthType: 'httpHeaderAuth',
      sendHeaders: true,
      specifyHeaders: 'keypair',
      headerParameters: { parameters: [HEADER_PHONE] },
      sendQuery: true,
      specifyQuery: 'keypair',
      queryParameters: {
        parameters: [
          { name: 'customer_name', value: expr("{{ $('Parse Command').item.json.args.customer_name }}") },
          { name: 'customer_phone', value: expr("{{ $('Parse Command').item.json.args.customer_phone }}") },
          { name: 'quotation_number', value: expr("{{ $('Parse Command').item.json.args.quotation_number }}") },
          { name: 'material_name', value: expr("{{ $('Parse Command').item.json.args.material_name }}") },
          { name: 'date_from', value: expr("{{ $('Parse Command').item.json.args.date_from }}") },
          { name: 'date_to', value: expr("{{ $('Parse Command').item.json.args.date_to }}") }
        ]
      }
    },
    credentials: { httpHeaderAuth: newCredential('Header Auth account') }
  }
});

// Search Quotations returns a JSON array, which n8n's HTTP Request node
// splits into one item per element -- Aggregate collapses it back into a
// single { results: [...] } item so Format Reply builds one WhatsApp
// message instead of firing once per matching quotation.
const aggregateSearchResults = node({
  type: 'n8n-nodes-base.aggregate',
  version: 1,
  config: {
    name: 'Aggregate Search Results',
    parameters: { aggregate: 'aggregateAllItemData', destinationFieldName: 'results' }
  }
});

const getQuotationForField = node({
  type: 'n8n-nodes-base.httpRequest',
  version: 4.4,
  config: {
    name: 'Get Quotation',
    parameters: {
      method: 'GET',
      url: expr("=https://cnc-shop-copilot.onrender.com/api/v1/quotations/{{ $('Parse Command').item.json.args.quotationNumber }}"),
      authentication: 'genericCredentialType',
      genericAuthType: 'httpHeaderAuth',
      sendHeaders: true,
      specifyHeaders: 'keypair',
      headerParameters: { parameters: [HEADER_PHONE] }
    },
    credentials: { httpHeaderAuth: newCredential('Header Auth account') }
  }
});

const needsPdfGeneration = ifElse({
  version: 2.3,
  config: {
    name: 'Needs PDF Generation?',
    parameters: {
      conditions: {
        options: { caseSensitive: true, leftValue: '', typeValidation: 'loose' },
        combinator: 'and',
        conditions: [
          { leftValue: expr("{{ $('Parse Command').item.json.args.field }}"), operator: { type: 'string', operation: 'equals' }, rightValue: 'pdf' },
          { leftValue: expr('{{ $json.pdf_url }}'), operator: { type: 'string', operation: 'empty' }, rightValue: '' }
        ]
      }
    }
  }
});

const generateQuotationPdf = node({
  type: 'n8n-nodes-base.httpRequest',
  version: 4.4,
  config: {
    name: 'Generate Quotation PDF',
    parameters: {
      method: 'POST',
      url: expr("=https://cnc-shop-copilot.onrender.com/api/v1/quotations/{{ $('Parse Command').item.json.args.quotationNumber }}/pdf"),
      authentication: 'genericCredentialType',
      genericAuthType: 'httpHeaderAuth',
      sendHeaders: true,
      specifyHeaders: 'keypair',
      headerParameters: { parameters: [HEADER_PHONE] }
    },
    credentials: { httpHeaderAuth: newCredential('Header Auth account') }
  }
});

const editQuotation = node({
  type: 'n8n-nodes-base.httpRequest',
  version: 4.4,
  config: {
    name: 'Edit Quotation',
    parameters: {
      method: 'PATCH',
      url: expr("=https://cnc-shop-copilot.onrender.com/api/v1/quotations/{{ $('Parse Command').item.json.args.quotationNumber }}"),
      authentication: 'genericCredentialType',
      genericAuthType: 'httpHeaderAuth',
      sendHeaders: true,
      specifyHeaders: 'keypair',
      headerParameters: { parameters: [HEADER_PHONE] },
      sendBody: true,
      contentType: 'json',
      specifyBody: 'json',
      jsonBody: {
        customer_name: expr("{{ $('Parse Command').item.json.args.customer_name }}"),
        customer_phone: expr("{{ $('Parse Command').item.json.args.customer_phone }}"),
        material_name: expr("{{ $('Parse Command').item.json.args.material_name }}"),
        length_value: expr("{{ $('Parse Command').item.json.args.length_value }}"),
        length_unit: expr("{{ $('Parse Command').item.json.args.length_unit }}"),
        width_value: expr("{{ $('Parse Command').item.json.args.width_value }}"),
        width_unit: expr("{{ $('Parse Command').item.json.args.width_unit }}"),
        thickness: expr("{{ $('Parse Command').item.json.args.thickness }}"),
        quantity: expr("{{ $('Parse Command').item.json.args.quantity }}"),
        waste_percent: expr("{{ $('Parse Command').item.json.args.waste_percent }}"),
        original_sheet_weight_manual: expr("{{ $('Parse Command').item.json.args.original_sheet_weight_manual }}"),
        remarks: expr("{{ $('Parse Command').item.json.args.remarks }}")
      }
    },
    credentials: { httpHeaderAuth: newCredential('Header Auth account') }
  }
});

const setSellingPrice = node({
  type: 'n8n-nodes-base.httpRequest',
  version: 4.4,
  config: {
    name: 'Set Selling Price',
    parameters: {
      method: 'PATCH',
      url: expr("=https://cnc-shop-copilot.onrender.com/api/v1/quotations/{{ $('Parse Command').item.json.args.quotationNumber }}/price"),
      authentication: 'genericCredentialType',
      genericAuthType: 'httpHeaderAuth',
      sendHeaders: true,
      specifyHeaders: 'keypair',
      headerParameters: { parameters: [HEADER_PHONE] },
      sendBody: true,
      contentType: 'json',
      specifyBody: 'json',
      jsonBody: {
        selling_price_per_kg: expr("{{ $('Parse Command').item.json.args.selling_price_per_kg }}")
      }
    },
    credentials: { httpHeaderAuth: newCredential('Header Auth account') }
  }
});

const recordActualAmount = node({
  type: 'n8n-nodes-base.httpRequest',
  version: 4.4,
  config: {
    name: 'Record Actual Amount',
    parameters: {
      method: 'PATCH',
      url: expr("=https://cnc-shop-copilot.onrender.com/api/v1/quotations/{{ $('Parse Command').item.json.args.quotationNumber }}/charged"),
      authentication: 'genericCredentialType',
      genericAuthType: 'httpHeaderAuth',
      sendHeaders: true,
      specifyHeaders: 'keypair',
      headerParameters: { parameters: [HEADER_PHONE] },
      sendBody: true,
      contentType: 'json',
      specifyBody: 'json',
      jsonBody: {
        actual_amount_charged: expr("{{ $('Parse Command').item.json.args.actual_amount_charged }}")
      }
    },
    credentials: { httpHeaderAuth: newCredential('Header Auth account') }
  }
});

const setSellingPriceConversation = node({
  type: 'n8n-nodes-base.httpRequest',
  version: 4.4,
  config: {
    name: 'Set Selling Price (Conversation)',
    parameters: {
      method: 'PATCH',
      url: expr("=https://cnc-shop-copilot.onrender.com/api/v1/quotations/{{ $('Parse Command').item.json.args.quotationNumber }}/price"),
      authentication: 'genericCredentialType',
      genericAuthType: 'httpHeaderAuth',
      sendHeaders: true,
      specifyHeaders: 'keypair',
      headerParameters: { parameters: [HEADER_PHONE] },
      sendBody: true,
      contentType: 'json',
      specifyBody: 'json',
      jsonBody: {
        selling_price_per_kg: expr("{{ $('Parse Command').item.json.args.selling_price_per_kg }}")
      }
    },
    credentials: { httpHeaderAuth: newCredential('Header Auth account') }
  }
});

const recordActualAmountConversation = node({
  type: 'n8n-nodes-base.httpRequest',
  version: 4.4,
  config: {
    name: 'Record Actual Amount (Conversation)',
    parameters: {
      method: 'PATCH',
      url: expr("=https://cnc-shop-copilot.onrender.com/api/v1/quotations/{{ $('Parse Command').item.json.args.quotationNumber }}/charged"),
      authentication: 'genericCredentialType',
      genericAuthType: 'httpHeaderAuth',
      sendHeaders: true,
      specifyHeaders: 'keypair',
      headerParameters: { parameters: [HEADER_PHONE] },
      sendBody: true,
      contentType: 'json',
      specifyBody: 'json',
      jsonBody: {
        actual_amount_charged: expr("{{ $('Parse Command').item.json.args.actual_amount_charged }}")
      }
    },
    credentials: { httpHeaderAuth: newCredential('Header Auth account') }
  }
});

const duplicateQuotation = node({
  type: 'n8n-nodes-base.httpRequest',
  version: 4.4,
  config: {
    name: 'Duplicate Quotation',
    parameters: {
      method: 'POST',
      url: expr("=https://cnc-shop-copilot.onrender.com/api/v1/quotations/{{ $('Parse Command').item.json.args.quotationNumber }}/duplicate"),
      authentication: 'genericCredentialType',
      genericAuthType: 'httpHeaderAuth',
      sendHeaders: true,
      specifyHeaders: 'keypair',
      headerParameters: { parameters: [HEADER_PHONE] }
    },
    credentials: { httpHeaderAuth: newCredential('Header Auth account') }
  }
});

const getDashboard = node({
  type: 'n8n-nodes-base.httpRequest',
  version: 4.4,
  config: {
    name: 'Get Dashboard',
    parameters: {
      method: 'GET',
      url: 'https://cnc-shop-copilot.onrender.com/api/v1/admin/reports/dashboard',
      authentication: 'genericCredentialType',
      genericAuthType: 'httpHeaderAuth',
      sendHeaders: true,
      specifyHeaders: 'keypair',
      headerParameters: { parameters: [HEADER_PHONE] }
    },
    credentials: { httpHeaderAuth: newCredential('Header Auth account') }
  }
});

const getWorkbookLink = node({
  type: 'n8n-nodes-base.httpRequest',
  version: 4.4,
  config: {
    name: 'Get Workbook Link',
    parameters: {
      method: 'GET',
      url: 'https://cnc-shop-copilot.onrender.com/api/v1/admin/reports/workbook',
      authentication: 'genericCredentialType',
      genericAuthType: 'httpHeaderAuth',
      sendHeaders: true,
      specifyHeaders: 'keypair',
      headerParameters: { parameters: [HEADER_PHONE] }
    },
    credentials: { httpHeaderAuth: newCredential('Header Auth account') }
  }
});

const formatUnknownReply = node({
  type: 'n8n-nodes-base.set',
  version: 3.4,
  config: {
    name: 'Format Unknown Reply',
    parameters: {
      mode: 'manual',
      assignments: { assignments: [{ id: 'unknown-output', name: 'output', type: 'string', value: expr('{{ $json.parseError }}') }] }
    }
  }
});

// Shared by every successful command branch -- reads the command/args from
// Parse Command and the backend response from whichever node ran last, and
// builds the one WhatsApp reply text. No AI -- plain template strings.
const formatReply = node({
  type: 'n8n-nodes-base.code',
  version: 2,
  config: {
    name: 'Format Reply',
    parameters: {
      mode: 'runOnceForEachItem',
      language: 'javaScript',
      jsCode: `
const command = $('Parse Command').item.json.command;
const args = $('Parse Command').item.json.args;

// Four of the conversational commands route through a Data Table save/clear
// node between the backend HTTP call and this node, so $json here is NOT
// reliably "whatever the backend just returned" for them -- it's whatever
// the last node in that specific branch produced. Name the real source.
const RESULT_SOURCE_NODE = {
  create_quotation_from_conversation: 'Create Quotation From Conversation',
  estimate_from_conversation: 'Estimate Quotation',
  set_price_from_conversation: 'Set Selling Price (Conversation)',
  record_charged: 'Record Actual Amount (Conversation)',
};
const result = RESULT_SOURCE_NODE[command]
  ? $(RESULT_SOURCE_NODE[command]).item.json
  : $json;

function money(value) {
  return value === null || value === undefined ? '-' : Number(value).toFixed(2);
}

function errorDetailText(res) {
  return typeof res.detail === 'string' ? res.detail : 'Something went wrong';
}

let output;

if (command === 'attach') {
  output = \`Got it -- file attached to \${args.quotationNumber}.\`;
} else if (command === 'update_rate') {
  output = \`Updated \${result.name}: density \${result.density} g/cm3, purchase rate is now \${money(result.purchase_rate)}, margin \${money(result.profit_margin)}%.\`;
} else if (command === 'search') {
  const list = result.results || [];
  output = list.length === 0
    ? 'No matching quotations found.'
    : \`Found \${list.length} quotation(s):\\n\` + list.map(q =>
        \`\${q.quotation_number} - \${q.customer_name} - \${(q.created_at || '').slice(0, 10)} - \${money(q.final_total)}\`
      ).join('\\n');
} else if (command === 'get_quotation_field') {
  if (args.field === 'pdf') {
    output = result.pdf_url ? \`PDF: \${result.pdf_url}\` : 'No PDF available yet.';
  } else if (args.field === 'dxf') {
    output = result.design_file_url ? \`Design file: \${result.design_file_url}\` : 'No design file attached yet.';
  } else {
    output = result.image_url ? \`Image: \${result.image_url}\` : 'No image attached yet.';
  }
} else if (command === 'edit') {
  output = Number(result.final_total) > 0
    ? \`Updated \${result.quotation_number}. New grand total: \${money(result.final_total)}.\`
    : \`Updated \${result.quotation_number}. Break-even cost per kg: \${money(result.subtotal)}. \` +
      \`Send "PRICE \${result.quotation_number} <price>" to price it.\`;
} else if (command === 'price') {
  output = \`Priced \${result.quotation_number} at \${money(result.selling_price_per_kg)}/kg.\\n\` +
    \`Final Quotation Amount: \${money(result.final_total)}\\nProfit: \${money(result.profit_amount)}\`;
} else if (command === 'set_price_from_conversation') {
  output = \`Priced \${result.quotation_number} at \${money(result.selling_price_per_kg)}/kg.\\n\` +
    \`Final Quotation Amount: \${money(result.final_total)}\\nProfit: \${money(result.profit_amount)}\\n\\n\` +
    \`Did you charge less or more than this amount?\\nReply: Same / More / Less / Not yet\`;
} else if (command === 'charged') {
  output = \`Recorded actual amount charged for \${result.quotation_number}: \${money(result.actual_amount_charged)} \` +
    \`(difference: \${money(result.amount_difference)}).\`;
} else if (command === 'record_charged') {
  output = \`Recorded actual amount charged for \${result.quotation_number}: \${money(result.actual_amount_charged)} \` +
    \`(difference: \${money(result.amount_difference)}).\\n\\n\` +
    \`Would you like to upload the design image?\\nReply Yes or Skip\`;
} else if (command === 'duplicate') {
  output = Number(result.final_total) > 0
    ? \`Duplicated as \${result.quotation_number}. Grand total: \${money(result.final_total)}.\`
    : \`Duplicated as \${result.quotation_number}. Send "PRICE \${result.quotation_number} <price>" to price it.\`;
} else if (command === 'dashboard') {
  const recent = (result.recent_quotations || []).map(q =>
    \`\${q.quotation_number} - \${q.customer_name} - \${money(q.final_total)}\`
  ).join('\\n');
  output = \`Total quotations: \${result.total_quotations}\\nToday: \${result.today_quotations}\\n\` +
    \`This month's revenue: \${money(result.monthly_revenue)}\\nMost used material: \${result.most_used_material || 'N/A'}\\n\\nRecent:\\n\${recent}\`;
} else if (command === 'sheet') {
  output = \`Excel workbook: \${result.workbook_url}\`;
} else if (command === 'create_quotation_from_conversation') {
  if (!result.quotation_number) {
    // Material not found -- the state machine already rolled back to
    // re-ask Material; this just relays why.
    output = \`\${errorDetailText(result)}. Please enter the Material.\`;
  } else {
    output = \`✅ Quotation Created\\nNumber: \${result.quotation_number}\\nMaterial: \${result.material_name}\\n\` +
      \`Estimated Weight Before Waste: \${result.net_weight} kg\\n\` +
      \`Waste (\${result.waste_percent}%): \${result.waste_weight} kg\\n\` +
      \`Final Estimated Weight: \${result.effective_weight} kg\\n\` +
      \`Original Sheet Cost: \${money(result.material_cost)}\\n\` +
      \`Break-even Cost Per Kg: \${money(result.subtotal)}\\n\\n\` +
      \`Enter Selling Price Per Kg\`;
  }
} else if (command === 'estimate_from_conversation') {
  output = result.effective_weight === undefined
    ? \`\${errorDetailText(result)}. Please enter the Material.\`
    : \`Estimated Final Weight: \${result.effective_weight} kg\\n\` +
      \`Estimated Break-even Cost Per Kg: \${money(result.breakeven_cost_per_kg)}\`;
} else if (command === 'attach_from_conversation') {
  output = 'Saved! ✅';
} else if (command === 'conversation_save_and_reply' || command === 'conversation_clear_and_reply') {
  output = args.replyText;
} else {
  output = 'Done.';
}

return { output };
`.trim()
    }
  }
});

const sendReply = node({
  type: 'n8n-nodes-base.whatsApp',
  version: 1.1,
  config: {
    name: 'Send WhatsApp Reply',
    parameters: {
      resource: 'message',
      operation: 'send',
      phoneNumberId: '1267017623156387', // CNC CoPilot Meta test number
      recipientPhoneNumber: expr("{{ $('WhatsApp Trigger').item.json.messages[0].from }}"),
      messageType: 'text',
      textBody: expr('{{ $json.output }}')
    },
    credentials: { whatsAppApi: newCredential('WhatsApp account') }
  },
  output: [{ messages: [{ id: 'wamid.reply123' }] }]
});

const architectureNote = sticky(
  '## Conversational assistant (no AI, single WhatsApp Trigger)\n' +
    'NEW QUOTATION and ESTIMATE now start a guided, one-question-at-a-time flow: Customer -> Material -> ' +
    'Length -> Width -> Thickness -> Quantity -> Waste% (ESTIMATE skips Customer/Quantity), then an optional ' +
    'round-up amount, then (quotation mode) Selling Price -> Same/More/Less charged question -> optional ' +
    'image upload. Conversation memory lives in the "whatsapp_conversation_state" Data Table (one row per ' +
    'employee phone, cleared on Cancel/Restart or once a guided flow completes -- there is no idle-timeout ' +
    'expiry, so an abandoned mid-flow row persists until the employee sends Cancel/Restart or finishes) ' +
    'since n8n executions are stateless per webhook call. All other ' +
    'commands (SEARCH, UPDATE RATE, EDIT, DUPLICATE, DASHBOARD, GET PDF/DXF/IMAGE, standalone ATTACH, and the ' +
    'old one-shot PRICE/CHARGED-by-number syntax) are unchanged and only reachable when no guided conversation ' +
    'is active for that employee. All arithmetic still happens in FastAPI, never here.\n\n' +
    '- Cancel/Restart work at any point in a guided flow; Back works during the field-collection stage only.\n' +
    '- Credentials: "WhatsApp OAuth account" (trigger), "WhatsApp account" (send/media), ' +
    '"Supabase Storage" (+ manual apikey header), "Header Auth account" (all backend calls). ' +
    'No Gemini/LLM credential needed anymore.',
  [whatsAppTrigger, isIncomingMessage, parseCommand, routeByCommand, sendReply],
  { color: 5 }
);

export default workflow('cnc-shop-copilot-assistant', 'CNC Shop Copilot - Assistant')
  .add(whatsAppTrigger)
  .to(isIncomingMessage)
  .to(getConversationState)
  .to(parseCommand)
  .to(
    hasParseError
      .onTrue(formatErrorReply.to(sendReply))
      .onFalse(
        routeByCommand
          .onCase(0, extractMediaId.to(getMediaUrl.to(downloadMedia.to(uploadToSupabaseStorage.to(attachFiles.to(formatReply))))))
          .onCase(1, updateMaterialRateByName.to(formatReply))
          .onCase(2, searchQuotations.to(aggregateSearchResults.to(formatReply)))
          .onCase(3, getQuotationForField.to(needsPdfGeneration.onTrue(generateQuotationPdf.to(formatReply)).onFalse(formatReply)))
          .onCase(4, editQuotation.to(formatReply))
          .onCase(5, setSellingPrice.to(formatReply))
          .onCase(6, recordActualAmount.to(formatReply))
          .onCase(7, duplicateQuotation.to(formatReply))
          .onCase(8, getDashboard.to(formatReply))
          .onCase(9, createQuotationFromConversation.to(
            quotationCreatedOk
              .onTrue(saveStateAfterQuotationCreated.to(formatReply))
              .onFalse(saveStateAfterMaterialNotFound.to(formatReply))
          ))
          .onCase(10, estimateQuotation.to(
            estimateOk
              .onTrue(clearConversationState.to(formatReply))
              .onFalse(saveStateAfterMaterialNotFound.to(formatReply))
          ))
          .onCase(11, setSellingPriceConversation.to(saveStateAfterPrice.to(formatReply)))
          .onCase(12, recordActualAmountConversation.to(saveStateAfterCharged.to(formatReply)))
          .onCase(13, clearConversationStateForAttach.to(extractMediaId.to(getMediaUrl.to(downloadMedia.to(uploadToSupabaseStorage.to(attachFiles.to(formatReply)))))))
          .onCase(14, saveConversationState.to(formatReply))
          .onCase(15, clearConversationState.to(formatReply))
          .onCase(16, getWorkbookLink.to(formatReply))
          .onCase(17, formatUnknownReply.to(sendReply))
      )
  )
  .add(formatReply)
  .to(sendReply)
  .add(architectureNote);
