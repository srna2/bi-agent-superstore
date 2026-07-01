# Superstore Data Warehouse ETL

This project implements a Star Schema data warehouse using PostgreSQL (Supabase) and a Python-based ETL process for the "Superstore" dataset, built as part of the IT 501 Business Intelligence final exam project.

## Project Structure

- `Superstore.csv`: Source dataset containing order-line-level sales transactions.
- `superstore_star_schema.sql`: DDL script that creates the dimension and fact tables in Supabase.
- `etl_superstore.py`: Main ETL script (Extract, Transform, Load).
- `.env`: Database connection credentials.
- `requirements.txt`: Python dependencies.

## Star Schema Design

The data is organized into a Star Schema for optimized analytical querying:

- **Fact Table**: `fact_sales` (measures: sales, quantity, discount, profit; grain = one row per order line item, traceable via `row_id`)
- **Dimension Tables**:
  - `dim_customer`: Customer ID, name, and segment.
  - `dim_product`: Product ID, category, sub-category, and product name (keyed on product ID + name, since product ID is not uniquely mapped to a single name in this dataset).
  - `dim_location`: Country, city, state, postal code, and region.
  - `dim_shipping`: Ship mode.
  - `dim_date`: Granular time dimension (year, month, month name, quarter, day, day of week), referenced twice from the fact table via `order_date_key` and `ship_date_key`.

## Prerequisites

- Python 3.10+
- Supabase project (PostgreSQL database)
- Virtual environment (recommended)

## Setup Instructions

1. **Install Dependencies**:
   ```bash
   pip install pandas psycopg2-binary python-dotenv
   ```

2. **Configure Environment**:
   Create a `.env` file in the root directory with your Supabase Session Pooler credentials (Direct Connection requires IPv6, which isn't available on all networks):
   ```env
   POSTGRES_HOST=aws-0-<region>.pooler.supabase.com
   POSTGRES_PORT=5432
   POSTGRES_DATABASE=postgres
   POSTGRES_USER=postgres.<project-ref>
   POSTGRES_PASSWORD=your_password
   ```

3. **Create the Schema**:
   Run `superstore_star_schema.sql` in the Supabase SQL Editor to create all tables.

4. **Run ETL Process**:
   Execute the Python script to clean the data and populate the database:
   ```bash
   python etl_superstore.py
   ```

## Built with Claude

This project was developed using Claude (Anthropic), via the claude.ai chat interface.

### Example Development Prompts

Here is the sequence of prompts used in this conversation:

#### 1. Schema Design & Validation
- `i now think i have to create star schema, is this query correct and do i run it in the script in supabase?` (provided a draft star schema DDL for the Superstore dataset)
- Reviewed and corrected: added a second date dimension link (`order_date_key` / `ship_date_key`), relaxed the `product_id` uniqueness constraint after discovering duplicate Product ID → Product Name mappings, added `row_id` for traceability, and added indexes.

#### 2. ETL Script Generation
- `i am now creating my py file based on this file... please modify this run_etl regarding my dataset, and everything that is needed to adjust regarding my superstore dataset` (provided an existing `OnlineRetail` ETL script as a template)
- Adapted the script to the Superstore schema: added `dim_location` and `dim_shipping` population, dual date-dimension mapping, postal code zero-padding, and `ON CONFLICT (row_id)` idempotency.

#### 3. Connection Troubleshooting
- `where is the problem` (shared a `psycopg2.OperationalError: could not translate host name` error along with Supabase connection screenshots)
- Diagnosed as an IPv6-only Direct Connection issue and resolved by switching to Supabase's Session Pooler (IPv4-compatible) connection details.

#### 4. Documentation
- `write this in the same form like this example` (requested this README, based on an example README template from a similar Online Retail project)

## Key Features

- **Idempotent Loads**: Uses `ON CONFLICT` clauses on all dimension tables and on `fact_sales.row_id` to prevent duplicate data if the script is run multiple times.
- **Data Cleaning**: Zero-pads postal codes to preserve leading zeros, strips whitespace from names, and deduplicates source rows.
- **Dual Date Dimension**: Both Order Date and Ship Date are mapped to `dim_date`, enabling shipping-delay and lead-time analysis.
- **Batch Processing**: Inserts data in batches of 1000 rows for better performance and memory management.