import pandas as pd
import psycopg2
from psycopg2.extras import execute_values
import os
import logging
from dotenv import load_dotenv

# Load environment variables from .env file
load_dotenv()

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)


def get_connection():
    """Establishes a connection to the PostgreSQL database."""
    return psycopg2.connect(
        host=os.getenv("POSTGRES_HOST"),
        port=os.getenv("POSTGRES_PORT"),
        database=os.getenv("POSTGRES_DATABASE"),
        user=os.getenv("POSTGRES_USER"),
        password=os.getenv("POSTGRES_PASSWORD")
    )

def insert_batches(cur, query, data, batch_size=1000, table_name=""):
    """Inserts data in batches and logs progress."""
    total = len(data)
    if total == 0:
        logging.info(f"No data to insert into {table_name}.")
        return
 
    for i in range(0, total, batch_size):
        batch = data[i:i + batch_size]
        execute_values(cur, query, batch)
        logging.info(f"Inserted {min(i + batch_size, total)}/{total} rows into {table_name}")


def run_etl():
    logging.info("Starting ETL process...")
 
    # 1. Load Source Data
    df = pd.read_csv('Superstore.csv', encoding='ISO-8859-1')
 
    # 2. Deduplication & Cleaning
    df = df.drop_duplicates()
    df['Order Date'] = pd.to_datetime(df['Order Date'], format='%m/%d/%Y')
    df['Ship Date'] = pd.to_datetime(df['Ship Date'], format='%m/%d/%Y')
 
    # Postal Code loses leading zeros when read as int (e.g. 02116 -> 2116).
    # Zero-pad back to 5 digits, matching US ZIP format.
    df['Postal Code'] = df['Postal Code'].astype(str).str.zfill(5)
 
    df['Customer Name'] = df['Customer Name'].str.strip()
    df['Product Name'] = df['Product Name'].str.strip()
 
    conn = get_connection()
    cur = conn.cursor()
 
    try:
        # 3. Populate Dimension: dim_customer
        customers = df[['Customer ID', 'Customer Name', 'Segment']].drop_duplicates(subset=['Customer ID'])
        insert_batches(cur, """
            INSERT INTO public.dim_customer (customer_id, customer_name, segment)
            VALUES %s
            ON CONFLICT (customer_id) DO NOTHING
        """, customers.values.tolist(), table_name="dim_customer")
 
        # 4. Populate Dimension: dim_product
        # NOTE: Product ID is not always unique to one Product Name in this
        # dataset, so the dimension's natural key is (product_id, product_name).
        products = df[['Product ID', 'Category', 'Sub-Category', 'Product Name']].drop_duplicates(
            subset=['Product ID', 'Product Name']
        )
        insert_batches(cur, """
            INSERT INTO public.dim_product (product_id, category, sub_category, product_name)
            VALUES %s
            ON CONFLICT (product_id, product_name) DO NOTHING
        """, products.values.tolist(), table_name="dim_product")
 
        # 5. Populate Dimension: dim_location
        locations = df[['Country', 'City', 'State', 'Postal Code', 'Region']].drop_duplicates()
        insert_batches(cur, """
            INSERT INTO public.dim_location (country, city, state, postal_code, region)
            VALUES %s
            ON CONFLICT (country, city, state, postal_code, region) DO NOTHING
        """, locations.values.tolist(), table_name="dim_location")
 
        # 6. Populate Dimension: dim_shipping
        shipping = df[['Ship Mode']].drop_duplicates()
        insert_batches(cur, """
            INSERT INTO public.dim_shipping (ship_mode)
            VALUES %s
            ON CONFLICT (ship_mode) DO NOTHING
        """, shipping.values.tolist(), table_name="dim_shipping")
 
        # 7. Populate Dimension: dim_date
        # Built from BOTH Order Date and Ship Date so every date referenced
        # by the fact table actually exists in dim_date (Ship Date extends
        # a few days past the last Order Date).
        all_dates = pd.concat([df['Order Date'], df['Ship Date']]).drop_duplicates()
        date_data = [(
            d.date(), d.year, d.month, d.strftime('%B'), (d.month - 1) // 3 + 1,
            d.day, d.strftime('%A')
        ) for d in all_dates]
        insert_batches(cur, """
            INSERT INTO public.dim_date (full_date, year, month, month_name, quarter, day, day_of_week)
            VALUES %s
            ON CONFLICT (full_date) DO NOTHING
        """, date_data, table_name="dim_date")
 
        # 8. Prepare and Populate Fact: fact_sales
        # Fetch surrogate keys to map business keys to warehouse keys
        cur.execute("SELECT customer_key, customer_id FROM public.dim_customer")
        cust_map = {row[1]: row[0] for row in cur.fetchall()}
 
        cur.execute("SELECT product_key, product_id, product_name FROM public.dim_product")
        prod_map = {(row[1], row[2]): row[0] for row in cur.fetchall()}
 
        cur.execute("""
            SELECT location_key, country, city, state, postal_code, region
            FROM public.dim_location
        """)
        loc_map = {(row[1], row[2], row[3], row[4], row[5]): row[0] for row in cur.fetchall()}
 
        cur.execute("SELECT shipping_key, ship_mode FROM public.dim_shipping")
        ship_map = {row[1]: row[0] for row in cur.fetchall()}
 
        cur.execute("SELECT date_key, full_date FROM public.dim_date")
        date_map = {row[1]: row[0] for row in cur.fetchall()}
 
        # Map business keys to surrogate keys
        df['customer_key'] = df['Customer ID'].map(cust_map)
        df['product_key'] = df.apply(
            lambda r: prod_map.get((r['Product ID'], r['Product Name'])), axis=1
        )
        df['location_key'] = df.apply(
            lambda r: loc_map.get((r['Country'], r['City'], r['State'], r['Postal Code'], r['Region'])),
            axis=1
        )
        df['shipping_key'] = df['Ship Mode'].map(ship_map)
        df['order_date_key'] = df['Order Date'].dt.date.map(date_map)
        df['ship_date_key'] = df['Ship Date'].dt.date.map(date_map)
 
        fact_cols = [
            'Row ID', 'Order ID', 'customer_key', 'product_key', 'location_key',
            'shipping_key', 'order_date_key', 'ship_date_key',
            'Sales', 'Quantity', 'Discount', 'Profit'
        ]
        fact_df = df[fact_cols].copy()
 
        # Drop rows missing any required FK (shouldn't happen if dims loaded correctly,
        # but guards against silent bad joins)
        required_keys = ['customer_key', 'product_key', 'location_key', 'shipping_key',
                          'order_date_key', 'ship_date_key']
        before = len(fact_df)
        fact_df = fact_df.dropna(subset=required_keys)
        dropped = before - len(fact_df)
        if dropped > 0:
            logging.warning(f"Dropped {dropped} rows from fact_sales due to missing dimension keys.")
 
        fact_data = []
        for row in fact_df.itertuples(index=False):
            fact_data.append((
                int(row[0]),                       # row_id
                str(row[1]),                        # order_id
                int(row[2]),                        # customer_key
                int(row[3]),                        # product_key
                int(row[4]),                        # location_key
                int(row[5]),                        # shipping_key
                int(row[6]),                        # order_date_key
                int(row[7]),                        # ship_date_key
                float(row[8]),                       # sales
                int(row[9]),                        # quantity
                float(row[10]),                      # discount
                float(row[11]),                      # profit
            ))
 
        logging.info(f"Total rows to insert into fact_sales: {len(fact_data)}")
 
        insert_batches(cur, """
            INSERT INTO public.fact_sales (
                row_id, order_id, customer_key, product_key, location_key,
                shipping_key, order_date_key, ship_date_key,
                sales, quantity, discount, profit
            )
            VALUES %s
            ON CONFLICT (row_id) DO NOTHING
        """, fact_data, table_name="fact_sales")
 
        conn.commit()
        logging.info("ETL process completed successfully.")
 
    except Exception as e:
        conn.rollback()
        logging.error(f"An error occurred: {e}")
        raise
    finally:
        cur.close()
        conn.close()


if __name__ == "__main__":
    run_etl()