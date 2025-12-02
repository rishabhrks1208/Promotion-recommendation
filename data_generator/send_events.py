import pandas as pd
from kafka import KafkaProducer
import json
import time

# Load your real CSV
df = pd.read_csv('C:/Users/sarth/Desktop/Promotion_Recommendation_System/Promotion-Recomendation-System/data/ecommerce_clickstream_transactions.csv')

EVENT_COLUMN = 'EventType'
PRODUCT_COLUMN = 'ProductID'
USER_COLUMN = 'UserID'
TIME_COLUMN = 'Timestamp'

df[EVENT_COLUMN] = df[EVENT_COLUMN].str.lower().str.strip()

EVENT_MAPPING = {
    'page_view': 'view',
    'product_view': 'view',
    'add_to_cart': 'add_to_cart',
    'purchase': 'purchase'
}

df = df[df[EVENT_COLUMN].isin(EVENT_MAPPING.keys())]

df['event_type'] = df[EVENT_COLUMN].map(EVENT_MAPPING)

df = df.dropna(subset=[USER_COLUMN, PRODUCT_COLUMN, TIME_COLUMN])

producer = KafkaProducer(
    bootstrap_servers='localhost:9092',
    value_serializer=lambda v: json.dumps(v).encode('utf-8')
)

# ✅ Produce to Kafka
for _, row in df.iterrows():
    event = {
        "customer_id": str(row[USER_COLUMN]),
        "product_id": str(row[PRODUCT_COLUMN]),
        "event_type": row['event_type'],
        "timestamp": row[TIME_COLUMN]
    }
    producer.send("customer_events", value=event)
    print("✅ Sent:", event)
    time.sleep(0.2)
