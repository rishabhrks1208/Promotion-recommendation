import streamlit as st
import psycopg2
import pandas as pd
import altair as alt
from datetime import datetime
import re 
import numpy as np 

# ---------------------------
# Page Config
# ---------------------------
st.set_page_config(
    page_title="💰 Retail Demand & Promotion Dashboard",
    layout="wide",
    initial_sidebar_state="expanded"
)

st.title("💰 Retail Demand & Promotion Dashboard")
st.markdown("A structured, industry-ready tool for analyzing product performance and driving strategic pricing and promotion decisions.")

# ---------------------------
# Database Connection
# ---------------------------
@st.cache_resource
def get_connection():
    # Attempt to connect to the PostgreSQL database
    try:
        conn = psycopg2.connect(
            host='localhost',
            port=5432,
            database='retail',
            user='postgres',
            password='password'
        )
        return conn
    except psycopg2.Error as e:
        st.error(f"Database Connection Error: {e}")
        st.stop() 

conn = get_connection()

# ---------------------------
# Core Data Loading Functions
# ---------------------------
@st.cache_data(ttl=600) 
def load_customer_events():
    # Load raw events data
    query = """
    SELECT product_id, event_type, customer_id, COUNT(*) as count
    FROM customer_events
    GROUP BY product_id, event_type, customer_id
    ORDER BY product_id;
    """
    return pd.read_sql_query(query, conn)

# Centralized function for aggregating events (for performance)
@st.cache_data(ttl=600)
def aggregate_events(events_df):
    """Aggregates raw event data into product-level metrics."""
    if events_df.empty:
        return pd.DataFrame({
            'product_id': [], 'views': [], 'carts': [], 'purchases': []
        })

    # 1. Aggregate events by product ID and event type
    grouped_events = events_df.groupby(['product_id', 'event_type'])['count'].sum().reset_index()

    # 2. Pivot to get counts for each event type in columns
    pivot_df = grouped_events.pivot_table(
        index='product_id',
        columns='event_type',
        values='count',
        fill_value=0
    ).reset_index()

    # 3. Clean up columns and ensure int types
    pivot_df.columns.name = None
    pivot_df = pivot_df.rename(columns={
        'add_to_cart': 'carts',
        'purchase': 'purchases',
        'view': 'views'
    })
    
    for col in ['views', 'carts', 'purchases']:
        if col in pivot_df.columns:
             pivot_df[col] = pivot_df[col].astype(int)

    return pivot_df

# Candidates function now uses the aggregated data
@st.cache_data 
def load_promotion_candidates(min_views=2):
    # This logic now runs on the cached, aggregated data for performance
    events_df = load_customer_events()
    
    # We load individual customer activity for the promotion candidates table
    query = """
    SELECT 
        customer_id,
        product_id,
        SUM(CASE WHEN event_type='view' THEN 1 ELSE 0 END) AS views,
        SUM(CASE WHEN event_type='add_to_cart' THEN 1 ELSE 0 END) AS carts,
        SUM(CASE WHEN event_type='purchase' THEN 1 ELSE 0 END) AS purchases
    FROM customer_events
    GROUP BY customer_id, product_id;
    """
    df = pd.read_sql_query(query, conn)
    
    df['views'] = df['views'].astype(int)
    df['purchases'] = df['purchases'].astype(int)
    
    # Filter for candidates
    return df[(df["views"] >= min_views) & (df["purchases"] == 0)]

@st.cache_data 
def load_active_promotions():
    query = """
    SELECT id, customer_id, product_id, discount_percent, created_at
    FROM promotions
    ORDER BY created_at DESC;
    """
    return pd.read_sql_query(query, conn)

# ---------------------------
# Data Manipulation / DB Logic
# ---------------------------
def insert_promotion(customer_id, product_id, discount_percent=20):
    
    def sanitize_id(id_value):
        try:
            return int(id_value)
        except ValueError:
            numeric_part = re.sub(r'\D', '', str(id_value))
            if numeric_part:
                return int(numeric_part)
            raise ValueError(f"Could not extract numeric ID from: {id_value}")
            
    cur = conn.cursor()
    try:
        cust_id_int = sanitize_id(customer_id)
        prod_id_int = sanitize_id(product_id)
        
        cur.execute("""
            INSERT INTO promotions (customer_id, product_id, discount_percent, created_at)
            VALUES (%s, %s, %s, %s)
        """, (cust_id_int, prod_id_int, int(discount_percent), datetime.now()))
        conn.commit()
        
        # Invalidate all related caches
        load_promotion_candidates.clear()
        load_active_promotions.clear()

    except psycopg2.Error as e:
        st.error(f"Error creating promotion: {e}")
        conn.rollback()
    except ValueError as e:
        st.error(f"Data sanitation error: {e}. Ensure IDs are consistent.")
        conn.rollback()
    finally:
        cur.close()

# ---------------------------
# Sidebar Filters 
# ---------------------------
st.sidebar.header("🔍 Data Filters")
event_filter = st.sidebar.multiselect(
    "Select Event Types",
    ["view", "add_to_cart", "purchase"],
    default=["view", "add_to_cart", "purchase"]
)
st.sidebar.markdown("---")
st.sidebar.markdown("**Promotion Eligibility Criteria**")
min_views = st.sidebar.slider("Minimum Views (Required for Promotion Suggestion: $Views \ge$)", 1, 10, 2)


# ---------------------------
# Tabs Layout
# ---------------------------
tab1, tab2, tab3 = st.tabs(["📊 Performance Overview", "🎯 Promotion Strategy", "🎁 Active Promotions"])

# Load dataframes once
events_df = load_customer_events()
aggregated_df = aggregate_events(events_df) # Use centralized aggregated data


# =========================================================================
# Tab 1: Performance Overview
# =========================================================================
with tab1:
    st.header("Product Performance Overview")
    
    # ------------------
    # 1. Key Performance Indicators (KPIs)
    # ------------------
    st.subheader("Key Activity Metrics (Filtered)")
    events_df_filtered = events_df[events_df["event_type"].isin(event_filter)]

    total_views = events_df_filtered[events_df_filtered['event_type']=='view']['count'].sum()
    total_carts = events_df_filtered[events_df_filtered['event_type']=='add_to_cart']['count'].sum()
    total_purchases = events_df_filtered[events_df_filtered['event_type']=='purchase']['count'].sum()
    
    # Calculate conversion metrics for KPIs
    view_to_cart_rate = (total_carts / total_views) * 100 if total_views > 0 else 0
    cart_to_purchase_rate = (total_purchases / total_carts) * 100 if total_carts > 0 else 0
    cart_abandonment_rate = 100 - cart_to_purchase_rate

    # New 6-column layout for enhanced metrics
    col1, col2, col3, col4, col5, col6 = st.columns(6) 
    col1.metric("👁️ Total Views", f"{total_views:,.0f}", help="Based on sidebar filter")
    col2.metric("🛒 Total Add-to-Carts", f"{total_carts:,.0f}")
    col3.metric("💳 Total Purchases", f"{total_purchases:,.0f}")
    col4.metric("V-to-C Rate", f"{view_to_cart_rate:.1f}%", help="Views to Cart Conversion")
    col5.metric("C-to-P Rate", f"{cart_to_purchase_rate:.1f}%", help="Cart to Purchase Conversion")
    col6.metric("🛑 Cart Abandon Rate", f"{cart_abandonment_rate:.1f}%", help="Percentage of carts that do not convert to purchase.")


    st.markdown("---")

    # ------------------
    # 2. Events per Product (Stacked Bar Chart - Simplified)
    # ------------------
    st.subheader("Activity Distribution Across Products")
    
    if not events_df_filtered.empty:
        # Aggregate the filtered data for the chart
        chart_data = events_df_filtered.groupby(['product_id', 'event_type'])['count'].sum().reset_index()
        
        # Sort by total count and take only the top 20 most active products for clarity
        top_products = chart_data.groupby('product_id')['count'].sum().nlargest(20).index.tolist()
        chart_data = chart_data[chart_data['product_id'].isin(top_products)]

        event_chart = alt.Chart(chart_data).mark_bar().encode(
            x=alt.X("product_id:N", title="Product ID (Top 20 by Total Activity)"),
            y=alt.Y("count:Q", title="Count"),
            color=alt.Color("event_type:N", title="Event Type", scale=alt.Scale(domain=['view', 'add_to_cart', 'purchase'], range=['#5C82FA', '#FFD700', '#FF6347'])),
            tooltip=["product_id", "event_type", "count"]
        ).properties(height=450).interactive()
        
        st.altair_chart(event_chart, use_container_width=True)
    else:
        st.info("No event data available or filters are too restrictive.")

    st.markdown("---")

    # ------------------
    # 3. Top Products for Brand USP
    # ------------------
    st.subheader("Brand/Product USP Analysis (Top 5 Performers)")
    
    if not aggregated_df.empty:
        
        # Calculate the top 5 for each metric from the *full* aggregated data
        top_5_views = aggregated_df.sort_values('views', ascending=False).head(5).assign(Metric='High Views (Marketing Success)')
        top_5_carts = aggregated_df.sort_values('carts', ascending=False).head(5).assign(Metric='High Carts (Desire Signal)')
        top_5_purchases = aggregated_df.sort_values('purchases', ascending=False).head(5).assign(Metric='High Purchases (Product-Market Fit)')
        
        combined_top_df = pd.concat([top_5_views, top_5_carts, top_5_purchases])
        
        # Melt the DataFrame back for Altair charting (Product ID, Metric, Count)
        melted_df = combined_top_df.melt(
            id_vars=['product_id', 'Metric'], 
            value_vars=['views', 'carts', 'purchases'], 
            var_name='Event_Type', 
            value_name='Count'
        )

        final_chart_df = melted_df[melted_df['Count'] > 0]
        
        # Faceted Chart
        base = alt.Chart(final_chart_df).encode(
            x=alt.X('Count:Q', title="Total Count"),
            y=alt.Y('product_id:N', sort='-x', title="Product ID"),
            color=alt.Color('Event_Type', title='Event Type')
        )
        
        chart = base.mark_bar().facet(
            row=alt.Row('Metric', header=alt.Header(titleOrient="bottom", labelOrient="bottom")),
        ).resolve_scale(x='independent', y='independent')
        
        st.altair_chart(chart, use_container_width=True)
        
        with st.expander("Interpretation Guide"):
            st.markdown("""
            This analysis highlights product performance across the funnel:
            * **High Views:** Indicates strong **Visual Appeal or Traffic**. (Top of Funnel)
            * **High Carts:** Indicates strong **Product Desire**. Use this for retargeting campaigns. (Mid Funnel)
            * **High Purchases:** Indicates strong **Product-Market Fit** (proven USP). This product may handle a price increase test. (Bottom of Funnel)
            """)

    else:
        st.info("Aggregated data is required for USP analysis.")

    st.markdown("---")
    
    # ------------------
    # 4. Product Event Drilldown (Advanced UX Feature)
    # ------------------
    st.subheader("🔍 Product Event Log Drilldown")
    
    if not aggregated_df.empty:
        product_options = aggregated_df['product_id'].tolist()
        
        col_select, col_empty = st.columns([1, 2])
        with col_select:
            selected_product = st.selectbox("Select a Product ID to Inspect Raw Data", product_options)
        
        if selected_product:
            drilldown_df = events_df[events_df['product_id'] == selected_product]
            
            # Use a container for visual grouping
            with st.container(border=True):
                st.markdown(f"**Raw Customer Event Data for Product:** `{selected_product}`")
                
                # Show event mix chart
                product_chart_data = drilldown_df.groupby('event_type')['count'].sum().reset_index()
                
                # Calculate percentages for the tooltip
                total_events = product_chart_data['count'].sum()
                product_chart_data['percentage'] = (product_chart_data['count'] / total_events) * 100
                
                product_chart = alt.Chart(product_chart_data).mark_arc(outerRadius=120, innerRadius=60).encode(
                    theta=alt.Theta("count", stack=True),
                    color=alt.Color("event_type", title="Event Type"),
                    order=alt.Order("count", sort="descending"),
                    tooltip=["event_type", alt.Tooltip("count", format=",.0f"), alt.Tooltip("percentage", format=".1f", title="Percent")]
                ).properties(title=f"Event Mix for {selected_product}")

                st.altair_chart(product_chart, use_container_width=True)
                
                st.dataframe(drilldown_df, use_container_width=True)
    else:
        st.info("No product data available for drilldown.")


# =========================================================================
# Tab 2: Promotion Strategy
# =========================================================================
with tab2:
    st.header("Demand Strategy: Pricing and Promotion")

    # ------------------
    # 1. Suggested Intervention Actions (Metric Cards - Optimized for Action)
    # ------------------
    st.subheader("Product Intervention Recommendations (Actionable Signals)")
    
    if not aggregated_df.empty:
        
        # Calculate conversion metrics to find high-friction products
        conversion_df = aggregated_df.copy()
        # Calculate (Carts - Purchases) / Carts, fill NaN (0 carts) and Inf (0 purchases) with 0
        conversion_df['abandonment_rate'] = (conversion_df['carts'] - conversion_df['purchases']) / np.where(conversion_df['carts'] > 0, conversion_df['carts'], np.nan)
        conversion_df['abandonment_rate'] = conversion_df['abandonment_rate'].fillna(0) # 0% if no carts

        # 1. Max Purchase Product (High Demand)
        max_purchase_row = aggregated_df.sort_values('purchases', ascending=False).iloc[0]
        
        # 2. High Cart Abandonment Product (Price Sensitive/Friction) - Prime Promo Candidate
        # Filter for products with at least 10 carts to avoid noise from low-activity products
        abandonment_candidates = conversion_df[conversion_df['carts'] >= 10]
        
        if abandonment_candidates.empty:
             # Fallback to general Max Cart row if few products have 10+ carts
             max_abandonment_row = aggregated_df.sort_values('carts', ascending=False).iloc[0]
             abandonment_label = "🎯 Max Carts (General Promo Candidate)"
             abandonment_delta = "ACTION: Standard Promotion"
             abandonment_value = f"{max_abandonment_row['product_id']} ({max_abandonment_row['carts']:,} Carts)"
        else:
            max_abandonment_row = abandonment_candidates.sort_values('abandonment_rate', ascending=False).iloc[0]
            abandonment_label = "🚨 High Abandonment (Prime Promo Target)"
            abandonment_delta = "ACTION: Deep Discount Promotion"
            abandonment_value = f"{max_abandonment_row['product_id']} ({max_abandonment_row['abandonment_rate'] * 100:.1f}% Abandonment)"
            

        # 3. Max Views / Low Cart Product (Top of Funnel Issue)
        conversion_df['view_to_cart_rate'] = np.where(conversion_df['views'] > 0, conversion_df['carts'] / conversion_df['views'], 0)
        # Find high view count, but low conversion to cart (Top 50% views, Bottom 50% V-to-C rate)
        view_check_candidates = conversion_df[
            (conversion_df['views'] >= conversion_df['views'].median()) & 
            (conversion_df['view_to_cart_rate'] <= conversion_df['view_to_cart_rate'].median())
        ]
        
        if view_check_candidates.empty:
            max_view_row = aggregated_df.sort_values('views', ascending=False).iloc[0]
            view_label = "👁️ Max Views (High Traffic)"
            view_delta = "ACTION: Check Marketing/UX"
            view_value = f"{max_view_row['product_id']} ({max_view_row['views']:,} Views)"
        else:
            max_view_row = view_check_candidates.sort_values('views', ascending=False).iloc[0]
            view_label = "📉 Low V-C Rate (UX/Content Issue)"
            view_delta = "ACTION: Review Product Page"
            view_value = f"{max_view_row['product_id']} ({max_view_row['view_to_cart_rate'] * 100:.1f}% V-C Rate)"


        col_purchase, col_abandon, col_view = st.columns(3)

        with col_purchase:
            st.metric(
                label="📈 Max Purchases (Pricing Candidate)",
                value=f"{max_purchase_row['product_id']} ({max_purchase_row['purchases']:,} Purchases)",
                delta="ACTION: Test Price Hike",
                delta_color="inverse"
            )

        with col_abandon:
            st.metric(
                label=abandonment_label,
                value=abandonment_value,
                delta=abandonment_delta,
                delta_color="off"
            )

        with col_view:
            st.metric(
                label=view_label,
                value=view_value,
                delta=view_delta,
                delta_color="off"
            )
        
        # Display the logic clearly in an expander
        with st.expander("Recommendation Logic: Why these actions?"):
            st.markdown("""
            This action plan focuses on maximizing profitability and fixing funnel friction:
            * **Max Purchases (Price Hike):** The product with the highest sales confirms high demand and inelasticity. Test a small price increase to improve margins.
            * **High Abandonment (Deep Discount):** Products generating high intent (carts) but failing to convert are likely price-sensitive. A targeted deep discount unlocks this "stuck" revenue.
            * **Low V-C Rate (UX/Content Check):** Products getting many views but poor conversion to cart suggest an issue at the product page level (bad images, poor description, confusing UX).
            """)
    else:
        st.info("Product activity data is required for intervention analysis.")

    st.markdown("---")

    # ------------------
    # 2. Promotion Candidate Generation Interface
    # ------------------
    st.subheader("Generate Targeted Promotions")

    # Reload candidates based on sidebar filter (min_views)
    promo_df = load_promotion_candidates(min_views=min_views)

    if promo_df.empty:
        st.success(f"✅ No customers are currently eligible for a 0-purchase promotion based on $Views \ge {min_views}$ criteria.")
    else:
        st.markdown(f"**Eligible Customer-Product Pairs** (*Views $\ge {min_views}$ and Purchases $= 0$*)")
        st.dataframe(promo_df, use_container_width=True)

        # Container for promotion creation controls
        with st.container(border=True):
            st.markdown("#### Create New Promotion")
            
            # Create user-friendly string representation for the select box
            option_strings = promo_df.apply(
                lambda r: f"Customer {r['customer_id']} - Product {r['product_id']} (Views: {r['views']})", 
                axis=1
            ).tolist()
            
            selected_row_str = st.selectbox(
                "Select Customer-Product Pair",
                option_strings,
                key='promo_select'
            )
            
            discount = st.slider("Discount Percent", 5, 50, 20, 5, key='promo_discount')

            if st.button("➕ Create Promotion", use_container_width=True):
                try:
                    # Filter the DataFrame based on the selected string to get the row
                    mask = promo_df.apply(
                        lambda r: f"Customer {r['customer_id']} - Product {r['product_id']} (Views: {r['views']})", 
                        axis=1
                    ) == selected_row_str
                    
                    row = promo_df[mask].iloc[0]
                    
                    # Insert into DB
                    insert_promotion(row["customer_id"], row["product_id"], discount)
                    
                    st.success(f"🎁 Promotion created for Customer {row['customer_id']} on Product {row['product_id']} with {discount}% discount! Updating data...")
                    # st.rerun() is removed here for deployment simplicity, usually required in real Streamlit apps.

                except Exception as e:
                    st.error(f"Error processing selection: {e}")
                
# =========================================================================
# Tab 3: Active Promotions
# =========================================================================
with tab3:
    st.header("Promotion Management & Reporting")
    promotions_df = load_active_promotions()

    # ------------------
    # 1. Active Promotions Table
    # ------------------
    st.subheader("Current Active Promotions")
    if promotions_df.empty:
        st.success("✅ No active promotions in the database.")
    else:
        st.dataframe(promotions_df, use_container_width=True)

    st.markdown("---")
    
    # ------------------
    # 2. Promotions by Product (Top 10 Chart)
    # ------------------
    st.subheader("Promotions Distribution by Product (Top 10)")
    
    if not promotions_df.empty:
        # Aggregate and sort to find the top products with promotions
        promo_counts = promotions_df.groupby('product_id').size().reset_index(name='Num_Promotions')
        top_promo_products = promo_counts.sort_values('Num_Promotions', ascending=False).head(10)

        # Plot the top 10
        promo_chart = alt.Chart(top_promo_products).mark_bar(color="#FFA500").encode(
            x=alt.X("product_id:N", title="Product ID (Top 10)"),
            y=alt.Y("Num_Promotions:Q", title="Number of Promotions"),
            tooltip=["product_id", "Num_Promotions"]
        ).properties(height=400)
        st.altair_chart(promo_chart, use_container_width=True)
        
        st.info(f"Showing the top {len(top_promo_products)} products with the highest number of active promotions.")
    else:
         st.info("No data to display in the promotions chart.")
