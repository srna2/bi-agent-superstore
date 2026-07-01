#!/usr/bin/env node

import 'dotenv/config';
import { Command } from 'commander';
import pkg from 'pg';
import axios from 'axios';

const { Client } = pkg;
const program = new Command();

function getClient() {
  return new Client({
    host: process.env.POSTGRES_HOST,
    database: process.env.POSTGRES_DATABASE,
    user: process.env.POSTGRES_USER,
    password: process.env.POSTGRES_PASSWORD,
    port: process.env.POSTGRES_PORT,
  });
}

async function generateSQL(question) {
  const schema = await fetchSchemaFromMCP();

  const response = await axios.post(
    "https://api.groq.com/openai/v1/chat/completions",
    {
      model: "llama-3.3-70b-versatile",
      messages: [
        {
          role: "system",
          content: `
You are a senior data analyst generating PostgreSQL SQL.

RULES:
- Output ONLY SQL
- Use ONLY this live schema from MCP:

${JSON.stringify(schema, null, 2)}

- Always use fact_sales as base table when needed
- Join using foreign keys

Return only SQL.
          `
        },
        {
          role: "user",
          content: question
        }
      ]
    },
    {
      headers: {
        Authorization: `Bearer ${process.env.GROQ_API_KEY}`,
        "Content-Type": "application/json"
      },
      timeout: 15000
    }
  );

  return response.data.choices[0].message.content
    .replace(/```sql/g, "")
    .replace(/```/g, "")
    .trim();
}

/* ---------------- EXEC SQL ---------------- */
async function runSQL(sql) {
  const client = getClient();
  await client.connect();
  const res = await client.query(sql);
  await client.end();
  return res.rows;
}

async function fetchSchemaFromMCP() {
  const res = await axios.get("http://localhost:3333/schema");
  return res.data.schema;
}

/* ---------------- CLI ---------------- */
program
  .argument('[question...]')
  .action(async (question) => {
    const q = question.join(" ");

    console.log("\n🧠 Question:", q);

    console.log("➡️ Generating SQL...");
    const sql = await generateSQL(q);

    console.log("\n🧾 SQL:\n", sql);

    console.log("➡️ Running SQL...");
    const result = await runSQL(sql);

    console.log("\n📊 Result:\n", result);
  });

program.parse();