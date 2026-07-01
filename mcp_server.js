import express from "express";
import pkg from "pg";
import "dotenv/config";
import cors from "cors";

const { Client } = pkg;

const app = express();
app.use(cors());
app.use(express.json());

function getClient() {
  return new Client({
    host: process.env.POSTGRES_HOST,
    database: process.env.POSTGRES_DATABASE,
    user: process.env.POSTGRES_USER,
    password: process.env.POSTGRES_PASSWORD,
    port: process.env.POSTGRES_PORT,
  });
}

app.get("/schema", async (req, res) => {
  const client = getClient();
  await client.connect();

  try {
    const tablesQuery = `
      SELECT table_name
      FROM information_schema.tables
      WHERE table_schema = 'public'
    `;

    const tablesResult = await client.query(tablesQuery);
    const tables = tablesResult.rows.map(r => r.table_name);

    const schema = {};

    for (const table of tables) {
      const colQuery = `
        SELECT column_name, data_type
        FROM information_schema.columns
        WHERE table_name = $1
      `;

      const cols = await client.query(colQuery, [table]);

      schema[table] = cols.rows.map(c => ({
        column: c.column_name,
        type: c.data_type,
      }));
    }

    res.json({
      database: "postgres",
      schema
    });

  } catch (err) {
    res.status(500).json({ error: err.message });
  } finally {
    await client.end();
  }
});

app.get("/tables", async (req, res) => {
  const client = getClient();
  await client.connect();

  const result = await client.query(`
    SELECT table_name
    FROM information_schema.tables
    WHERE table_schema = 'public'
  `);

  await client.end();

  res.json(result.rows.map(r => r.table_name));
});

const PORT = 3333;

app.listen(PORT, () => {
  console.log(`MCP Server running on http://localhost:${PORT}`);
});