import streamlit as st
import pandas as pd
import mysql.connector
from mysql.connector import Error
from datetime import date


db = st.secrets["mysql"]
DB_CONFIG = {
    "host": db["host"],
    "port": db["port"],
    "user": db["username"],
    "password": db["password"],
    "database": db["database"],
}

st.set_page_config(
    page_title="Raw Material & Inventory System",
    page_icon="📦",
    layout="wide"
)

def get_connection():
    return mysql.connector.connect(**DB_CONFIG)

def read_query(sql, params=None):
    conn = get_connection()
    try:
        cursor = conn.cursor(dictionary=True)
        cursor.execute(sql, params or ())
        rows = cursor.fetchall()
        cursor.close()
        return pd.DataFrame(rows)
    finally:
        conn.close()

def execute_query(sql, params=None):
    conn = get_connection()
    try:
        cursor = conn.cursor()
        cursor.execute(sql, params or ())
        conn.commit()
        cursor.close()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def get_values(sql, params=None):
    df = read_query(sql, params)
    if df.empty:
        return []
    return df.iloc[:, 0].tolist()


def show_error(error):
    st.error(f"Operasi gagal: {error}")
    st.info(
        "Periksa kembali data yang dimasukkan. Jika data terhubung dengan "
        "tabel lain melalui foreign key, data tersebut mungkin belum boleh dihapus."
    )


def refresh():
    st.rerun()


def get_purchase_summary(purchase_id):
    df = read_query(
        """
        SELECT
            p.Purchase_ID,
            p.Purchase_Quantity,
            COALESCE(SUM(it.Inventory_Quantity), 0) AS Received_Quantity
        FROM purchase p
        LEFT JOIN inventory_transaction it
            ON p.Purchase_ID = it.Purchase_ID
        WHERE p.Purchase_ID = %s
        GROUP BY p.Purchase_ID, p.Purchase_Quantity
        """,
        (purchase_id,)
    )
    return df.iloc[0] if not df.empty else None


def update_purchase_status(cursor, purchase_id):
    cursor.execute(
        """
        SELECT
            p.Purchase_Quantity,
            COALESCE(SUM(it.Inventory_Quantity), 0) AS Received_Quantity
        FROM purchase p
        LEFT JOIN inventory_transaction it
            ON p.Purchase_ID = it.Purchase_ID
        WHERE p.Purchase_ID = %s
        GROUP BY p.Purchase_ID, p.Purchase_Quantity
        """,
        (purchase_id,)
    )
    row = cursor.fetchone()
    if row:
        status = (
            "Delivered"
            if float(row[1]) >= float(row[0])
            else "Partial"
        )
        cursor.execute(
            "UPDATE purchase SET Delivery_Status = %s WHERE Purchase_ID = %s",
            (status, purchase_id)
        )


def generate_inventory_id(cursor):
    cursor.execute(
        """
        SELECT MAX(CAST(SUBSTRING(Inventory_Transaction_ID, 4) AS UNSIGNED))
        FROM inventory_transaction
        WHERE Inventory_Transaction_ID LIKE 'INV%'
        """
    )
    result = cursor.fetchone()[0]
    next_number = (int(result) if result is not None else 0) + 1
    return f"INV{next_number:05d}"

st.sidebar.title("📦 Raw Material System")
st.sidebar.caption("Purchase & Inventory Management")
page = st.sidebar.radio(
    "Pilih halaman",
    [
        "Dashboard",
        "Purchase Management",
        "Inventory Receiving",
        "Inventory Management",
        "Master Data",
    ],
)
st.sidebar.divider()
st.sidebar.caption("Database: kelompok7")


if page == "Dashboard":
    st.title("Dashboard")
    st.write(
        "Tampilan gabungan data Purchase, Inventory Transaction, Material, "
        "Supplier, dan Location. Relasi utama penggabungan mengikuti Purchase_ID."
    )

    try:
        # Ringkasan singkat tetap ditampilkan di bagian atas dashboard.
        materials = read_query("SELECT COUNT(*) AS total FROM material")
        purchases = read_query("SELECT COUNT(*) AS total FROM purchase")
        suppliers = read_query("SELECT COUNT(*) AS total FROM supplier")
        stock = read_query(
            "SELECT COALESCE(SUM(Inventory_Quantity), 0) AS total "
            "FROM inventory_transaction"
        )

        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Jenis Material", int(materials.iloc[0]["total"]))
        c2.metric("Transaksi Purchase", int(purchases.iloc[0]["total"]))
        c3.metric("Jumlah Supplier", int(suppliers.iloc[0]["total"]))
        c4.metric("Total Barang Masuk", float(stock.iloc[0]["total"]))

        st.divider()
        st.subheader("Combined Data / Data Gabungan")
        st.caption(
            "Satu baris mewakili satu transaksi penerimaan. Jika satu Purchase_ID "
            "memiliki beberapa penerimaan, Purchase akan muncul beberapa kali. "
            "Purchase yang belum memiliki penerimaan tetap ditampilkan dengan "
            "kolom inventory kosong."
        )

        combined_df = read_query(
            """
            SELECT
                p.Purchase_ID AS Purchase_ID,
                p.Purchase_Date AS Purchase_Date,
                p.Supplier_ID AS Supplier_ID,
                s.Supplier_Name AS Supplier_Name,
                s.Supplier_Category AS Supplier_Category,
                s.City AS Supplier_City,
                l.State AS Supplier_State,
                p.Material_ID AS Material_ID,
                m.Material_Name AS Material_Name,
                m.Material_Category AS Material_Category,
                m.Unit_of_Measure AS Unit_of_Measure,
                m.Standard_Unit_Cost AS Standard_Unit_Cost,
                m.Reorder_Level AS Reorder_Level,
                m.Material_Status AS Material_Status,
                p.Purchase_Quantity AS Purchase_Quantity,
                p.Unit_Cost AS Purchase_Unit_Cost,
                p.Discount_Percent AS Discount_Percent,
                p.GST_Percent AS GST_Percent,
                p.Delivery_Status AS Delivery_Status,
                it.Inventory_Transaction_ID AS Inventory_Transaction_ID,
                it.Inventory_Transaction_Date AS Inventory_Transaction_Date,
                it.Transaction_Type AS Transaction_Type,
                it.Inventory_Quantity AS Inventory_Quantity,
                it.Warehouse AS Warehouse,
                COALESCE(received.Total_Received, 0) AS Total_Received,
                p.Purchase_Quantity - COALESCE(received.Total_Received, 0) AS Remaining_Quantity,
                COALESCE(stock_by_material.Current_Stock, 0) AS Current_Stock,
                CASE
                    WHEN COALESCE(stock_by_material.Current_Stock, 0) = 0 THEN 'Out of Stock'
                    WHEN COALESCE(stock_by_material.Current_Stock, 0) <= m.Reorder_Level THEN 'Low Stock'
                    ELSE 'In Stock'
                END AS Stock_Status
            FROM purchase p
            LEFT JOIN supplier s ON p.Supplier_ID = s.Supplier_ID
            LEFT JOIN location l ON s.City = l.City
            LEFT JOIN material m ON p.Material_ID = m.Material_ID
            LEFT JOIN inventory_transaction it ON p.Purchase_ID = it.Purchase_ID
            LEFT JOIN (
                SELECT Purchase_ID, SUM(Inventory_Quantity) AS Total_Received
                FROM inventory_transaction
                GROUP BY Purchase_ID
            ) received ON p.Purchase_ID = received.Purchase_ID
            LEFT JOIN (
                SELECT Material_ID, SUM(Inventory_Quantity) AS Current_Stock
                FROM inventory_transaction
                GROUP BY Material_ID
            ) stock_by_material ON p.Material_ID = stock_by_material.Material_ID
            ORDER BY p.Purchase_Date DESC, p.Purchase_ID, it.Inventory_Transaction_Date
            """
        )

        if combined_df.empty:
            st.info("Belum ada data purchase untuk digabungkan.")
        else:
            all_columns = combined_df.columns.tolist()
            default_columns = all_columns.copy()
            selected_columns = st.multiselect(
                "SELECT — Pilih kolom yang ingin ditampilkan",
                options=all_columns,
                default=default_columns,
                help="Pilih satu atau beberapa kolom. Semua kolom dipilih secara default."
            )

            st.markdown("**WHERE — Atur filter data**")
            st.caption(
                "Tambahkan kondisi seperti SQL WHERE. Contoh: Delivery_Status = Partial "
                "atau Supplier_City = Jakarta. Beberapa kondisi akan digabungkan dengan AND."
            )

            if "dashboard_filter_rows" not in st.session_state:
                st.session_state.dashboard_filter_rows = 1

            add_col, clear_col = st.columns([1, 1])
            with add_col:
                if st.button("+ Tambah kondisi WHERE", key="add_dashboard_filter"):
                    st.session_state.dashboard_filter_rows += 1
            with clear_col:
                if st.button("Reset filter", key="reset_dashboard_filter"):
                    st.session_state.dashboard_filter_rows = 1
                    st.rerun()

            filter_conditions = []
            operators = ["=", "!=", "contains", ">", ">=", "<", "<=", "IS EMPTY", "IS NOT EMPTY"]
            for idx in range(st.session_state.dashboard_filter_rows):
                with st.container(border=True):
                    f1, f2, f3 = st.columns([2, 1, 2])
                    field = f1.selectbox(
                        f"Kolom #{idx + 1}", all_columns,
                        key=f"dashboard_filter_field_{idx}"
                    )
                    operator = f2.selectbox(
                        "Operator", operators,
                        key=f"dashboard_filter_operator_{idx}"
                    )
                    filter_value = ""
                    if operator not in ["IS EMPTY", "IS NOT EMPTY"]:
                        filter_value = f3.text_input(
                            "Nilai", key=f"dashboard_filter_value_{idx}",
                            placeholder="Masukkan nilai filter"
                        )
                    else:
                        f3.caption("Operator ini tidak membutuhkan nilai.")
                    filter_conditions.append((field, operator, filter_value))

            filtered_df = combined_df.copy()
            for field, operator, raw_value in filter_conditions:
                series = filtered_df[field]
                if operator == "IS EMPTY":
                    filtered_df = filtered_df[series.isna() | (series.astype(str).str.strip() == "")]
                    continue
                if operator == "IS NOT EMPTY":
                    filtered_df = filtered_df[series.notna() & (series.astype(str).str.strip() != "")]
                    continue
                if raw_value == "":
                    continue
                if operator == "contains":
                    filtered_df = filtered_df[
                        series.astype(str).str.contains(raw_value, case=False, na=False, regex=False)
                    ]
                    continue

                # Bandingkan angka dan tanggal sebagai tipe data aslinya jika memungkinkan.
                numeric_columns = {
                    "Standard_Unit_Cost", "Reorder_Level", "Purchase_Quantity",
                    "Purchase_Unit_Cost", "Discount_Percent", "GST_Percent",
                    "Inventory_Quantity", "Total_Received", "Remaining_Quantity",
                    "Current_Stock"
                }
                date_columns = {"Purchase_Date", "Inventory_Transaction_Date"}
                if field in numeric_columns:
                    compare_value = pd.to_numeric(raw_value, errors="coerce")
                    if pd.isna(compare_value):
                        st.warning(f"Nilai filter untuk {field} harus berupa angka.")
                        continue
                    left = pd.to_numeric(series, errors="coerce")
                elif field in date_columns:
                    compare_value = pd.to_datetime(raw_value, errors="coerce")
                    if pd.isna(compare_value):
                        st.warning(f"Nilai filter untuk {field} harus berupa tanggal, contoh 2026-12-02.")
                        continue
                    left = pd.to_datetime(series, errors="coerce")
                else:
                    compare_value = raw_value
                    left = series.astype(str)

                if operator == "=":
                    filtered_df = filtered_df[left == compare_value]
                elif operator == "!=":
                    filtered_df = filtered_df[left != compare_value]
                elif operator == ">":
                    filtered_df = filtered_df[left > compare_value]
                elif operator == ">=":
                    filtered_df = filtered_df[left >= compare_value]
                elif operator == "<":
                    filtered_df = filtered_df[left < compare_value]
                elif operator == "<=":
                    filtered_df = filtered_df[left <= compare_value]

            st.write(f"**Hasil: {len(filtered_df)} baris** dari {len(combined_df)} baris data gabungan.")
            if selected_columns:
                st.dataframe(
                    filtered_df[selected_columns],
                    use_container_width=True,
                    hide_index=True
                )
                csv_data = filtered_df[selected_columns].to_csv(index=False).encode("utf-8-sig")
                st.download_button(
                    "Download hasil SELECT sebagai CSV",
                    data=csv_data,
                    file_name="combined_purchase_inventory_data.csv",
                    mime="text/csv"
                )
            else:
                st.warning("Pilih minimal satu kolom untuk ditampilkan.")

    except Error as e:
        show_error(e)


# =========================================================
# 5. PURCHASE MANAGEMENT
# =========================================================
elif page == "Purchase Management":
    st.title("Purchase Management")
    st.write("Kelola transaksi pembelian bahan baku dari supplier.")

    tab_view, tab_add, tab_edit, tab_delete = st.tabs(
        ["Lihat Purchase", "Tambah Purchase", "Update Purchase", "Hapus Purchase"]
    )

    with tab_view:
        df = read_query(
            """
            SELECT
                p.Purchase_ID,
                p.Purchase_Date,
                s.Supplier_Name,
                m.Material_Name,
                p.Purchase_Quantity,
                COALESCE(r.Received_Quantity, 0) AS Received_Quantity,
                p.Purchase_Quantity - COALESCE(r.Received_Quantity, 0) AS Remaining_Quantity,
                p.Unit_Cost,
                p.Discount_Percent,
                p.GST_Percent,
                p.Delivery_Status
            FROM purchase p
            JOIN supplier s ON p.Supplier_ID = s.Supplier_ID
            JOIN material m ON p.Material_ID = m.Material_ID
            LEFT JOIN (
                SELECT Purchase_ID, SUM(Inventory_Quantity) AS Received_Quantity
                FROM inventory_transaction
                GROUP BY Purchase_ID
            ) r ON p.Purchase_ID = r.Purchase_ID
            ORDER BY p.Purchase_Date DESC
            """
        )
        st.dataframe(df, use_container_width=True, hide_index=True)

    with tab_add:
        st.subheader("Tambah transaksi pembelian")
        material_options = get_values(
            "SELECT Material_ID FROM material WHERE Material_Status = 'Active' ORDER BY Material_ID"
        )
        supplier_options = get_values(
            "SELECT Supplier_ID FROM supplier WHERE Supplier_Status = 'Active' ORDER BY Supplier_ID"
        )

        if not material_options or not supplier_options:
            st.warning("Tambahkan material dan supplier aktif terlebih dahulu di menu Master Data.")
        else:
            with st.form("add_purchase_form"):
                purchase_id = st.text_input("Purchase ID", placeholder="Contoh: PUR0100")
                purchase_date = st.date_input("Tanggal pembelian", value=date.today())
                supplier_id = st.selectbox("Supplier", supplier_options)
                material_id = st.selectbox("Material", material_options)
                quantity = st.number_input("Jumlah pembelian", min_value=1, step=1)
                unit_cost = st.number_input("Harga per unit", min_value=0.0, step=100.0)
                discount = st.number_input("Discount (%)", min_value=0, max_value=100, step=1)
                gst = st.number_input("GST (%)", min_value=0, max_value=100, step=1)
                submitted = st.form_submit_button("Simpan Purchase")

                if submitted:
                    try:
                        if not purchase_id.strip():
                            st.warning("Purchase ID wajib diisi.")
                        else:
                            execute_query(
                                """
                                INSERT INTO purchase
                                (Purchase_ID, Purchase_Date, Supplier_ID, Material_ID,
                                 Purchase_Quantity, Unit_Cost, Discount_Percent,
                                 GST_Percent, Delivery_Status)
                                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, 'Partial')
                                """,
                                (
                                    purchase_id.strip().upper(), purchase_date,
                                    supplier_id, material_id, int(quantity),
                                    float(unit_cost), int(discount), int(gst)
                                )
                            )
                            st.success("Purchase berhasil ditambahkan.")
                            refresh()
                    except Error as e:
                        show_error(e)

    with tab_edit:
        purchase_ids = get_values("SELECT Purchase_ID FROM purchase ORDER BY Purchase_ID")
        if purchase_ids:
            selected_id = st.selectbox("Pilih Purchase ID yang akan di-update", purchase_ids, key="edit_purchase_select")
            current = read_query(
                "SELECT * FROM purchase WHERE Purchase_ID = %s", (selected_id,)
            ).iloc[0]

            material_options = get_values("SELECT Material_ID FROM material ORDER BY Material_ID")
            supplier_options = get_values("SELECT Supplier_ID FROM supplier ORDER BY Supplier_ID")

            with st.form("edit_purchase_form"):
                new_date = st.date_input(
                    "Tanggal pembelian",
                    value=pd.to_datetime(current["Purchase_Date"]).date()
                )
                new_supplier = st.selectbox(
                    "Supplier", supplier_options,
                    index=supplier_options.index(current["Supplier_ID"])
                )
                new_material = st.selectbox(
                    "Material", material_options,
                    index=material_options.index(current["Material_ID"])
                )
                new_quantity = st.number_input(
                    "Jumlah pembelian", min_value=1, step=1,
                    value=int(current["Purchase_Quantity"])
                )
                new_cost = st.number_input(
                    "Harga per unit", min_value=0.0, step=100.0,
                    value=float(current["Unit_Cost"])
                )
                new_discount = st.number_input(
                    "Discount (%)", min_value=0, max_value=100, step=1,
                    value=int(current["Discount_Percent"])
                )
                new_gst = st.number_input(
                    "GST (%)", min_value=0, max_value=100, step=1,
                    value=int(current["GST_Percent"])
                )
                submitted = st.form_submit_button("Update Purchase")

                if submitted:
                    try:
                        summary = get_purchase_summary(selected_id)
                        received = float(summary["Received_Quantity"])
                        if int(new_quantity) < received:
                            st.error(
                                f"Jumlah pembelian tidak boleh lebih kecil dari barang yang sudah diterima ({received:g})."
                            )
                        else:
                            execute_query(
                                """
                                UPDATE purchase
                                SET Purchase_Date=%s, Supplier_ID=%s, Material_ID=%s,
                                    Purchase_Quantity=%s, Unit_Cost=%s,
                                    Discount_Percent=%s, GST_Percent=%s
                                WHERE Purchase_ID=%s
                                """,
                                (
                                    new_date, new_supplier, new_material,
                                    int(new_quantity), float(new_cost),
                                    int(new_discount), int(new_gst), selected_id
                                )
                            )
                            st.success("Data purchase berhasil di-update.")
                            refresh()
                    except Error as e:
                        show_error(e)
        else:
            st.info("Belum ada data purchase.")

    with tab_delete:
        purchase_ids = get_values("SELECT Purchase_ID FROM purchase ORDER BY Purchase_ID")
        if purchase_ids:
            delete_id = st.selectbox("Pilih Purchase ID yang akan dihapus", purchase_ids, key="delete_purchase_select")
            st.warning("Purchase yang sudah memiliki transaksi penerimaan tidak dapat dihapus.")
            if st.button("Hapus Purchase", type="primary"):
                try:
                    execute_query(
                        "DELETE FROM purchase WHERE Purchase_ID = %s", (delete_id,)
                    )
                    st.success("Purchase berhasil dihapus.")
                    refresh()
                except Error as e:
                    show_error(e)
        else:
            st.info("Belum ada data purchase.")


# =========================================================
# 6. INVENTORY RECEIVING
# =========================================================
elif page == "Inventory Receiving":
    st.title("Inventory Receiving")
    st.write("Catat barang yang benar-benar sudah diterima oleh gudang.")

    tab_add, tab_history = st.tabs(["Catat Penerimaan", "Riwayat Penerimaan"])

    with tab_add:
        pending = read_query(
            """
            SELECT
                p.Purchase_ID,
                p.Purchase_Date,
                m.Material_ID,
                m.Material_Name,
                p.Purchase_Quantity,
                COALESCE(r.Received_Quantity, 0) AS Received_Quantity,
                p.Purchase_Quantity - COALESCE(r.Received_Quantity, 0) AS Remaining_Quantity,
                p.Delivery_Status
            FROM purchase p
            JOIN material m ON p.Material_ID = m.Material_ID
            LEFT JOIN (
                SELECT Purchase_ID, SUM(Inventory_Quantity) AS Received_Quantity
                FROM inventory_transaction
                GROUP BY Purchase_ID
            ) r ON p.Purchase_ID = r.Purchase_ID
            WHERE p.Purchase_Quantity > COALESCE(r.Received_Quantity, 0)
            ORDER BY p.Purchase_Date
            """
        )

        if pending.empty:
            st.success("Tidak ada purchase yang menunggu penerimaan barang.")
        else:
            st.dataframe(pending, use_container_width=True, hide_index=True)
            purchase_options = pending["Purchase_ID"].tolist()

            with st.form("receiving_form"):
                selected_purchase = st.selectbox("Pilih Purchase ID", purchase_options)
                selected_row = pending[pending["Purchase_ID"] == selected_purchase].iloc[0]
                st.caption(
                    f"Material: {selected_row['Material_Name']} | "
                    f"Sisa yang belum diterima: {selected_row['Remaining_Quantity']} "
                )
                receive_date = st.date_input("Tanggal penerimaan", value=date.today())
                receive_qty = st.number_input(
                    "Jumlah yang diterima",
                    min_value=1,
                    max_value=int(selected_row["Remaining_Quantity"]),
                    step=1
                )
                warehouse = st.text_input(
                    "Warehouse", value="Raw Material Warehouse"
                )
                submitted = st.form_submit_button("Simpan Penerimaan")

                if submitted:
                    conn = None
                    try:
                        if not warehouse.strip():
                            st.warning("Nama warehouse wajib diisi.")
                        else:
                            conn = get_connection()
                            cursor = conn.cursor()
                            cursor.execute(
                                """
                                SELECT Purchase_Quantity, Material_ID
                                FROM purchase
                                WHERE Purchase_ID = %s
                                FOR UPDATE
                                """,
                                (selected_purchase,)
                            )
                            purchase_row = cursor.fetchone()

                            cursor.execute(
                                """
                                SELECT COALESCE(SUM(Inventory_Quantity), 0)
                                FROM inventory_transaction
                                WHERE Purchase_ID = %s
                                """,
                                (selected_purchase,)
                            )
                            already_received = float(cursor.fetchone()[0])
                            remaining = float(purchase_row[0]) - already_received

                            if int(receive_qty) > remaining:
                                raise ValueError(
                                    f"Jumlah melebihi sisa pembelian ({remaining:g})."
                                )

                            inventory_id = generate_inventory_id(cursor)
                            cursor.execute(
                                """
                                INSERT INTO inventory_transaction
                                (Inventory_Transaction_ID, Material_ID,
                                 Inventory_Transaction_Date, Transaction_Type,
                                 Inventory_Quantity, Warehouse, Purchase_ID)
                                VALUES (%s, %s, %s, 'Purchase Receipt', %s, %s, %s)
                                """,
                                (
                                    inventory_id, purchase_row[1], receive_date,
                                    float(receive_qty), warehouse.strip(),
                                    selected_purchase
                                )
                            )
                            update_purchase_status(cursor, selected_purchase)
                            conn.commit()
                            cursor.close()
                            st.success(
                                f"Penerimaan berhasil disimpan dengan ID {inventory_id}."
                            )
                            refresh()
                    except Exception as e:
                        if conn:
                            conn.rollback()
                        show_error(e)
                    finally:
                        if conn:
                            conn.close()

    with tab_history:
        history = read_query(
            """
            SELECT
                it.Inventory_Transaction_ID,
                it.Inventory_Transaction_Date,
                it.Purchase_ID,
                m.Material_Name,
                it.Transaction_Type,
                it.Inventory_Quantity,
                m.Unit_of_Measure,
                it.Warehouse
            FROM inventory_transaction it
            JOIN material m ON it.Material_ID = m.Material_ID
            ORDER BY it.Inventory_Transaction_Date DESC
            """
        )
        st.dataframe(history, use_container_width=True, hide_index=True)


# =========================================================
# 7. INVENTORY MANAGEMENT
# =========================================================
elif page == "Inventory Management":
    st.title("Inventory Management")
    st.write("Lihat stok berdasarkan total barang yang sudah diterima.")

    stock = read_query(
        """
        SELECT
            m.Material_ID,
            m.Material_Name,
            m.Material_Category,
            m.Unit_of_Measure,
            COALESCE(SUM(it.Inventory_Quantity), 0) AS Current_Stock,
            m.Reorder_Level,
            CASE
                WHEN COALESCE(SUM(it.Inventory_Quantity), 0) <= m.Reorder_Level
                THEN 'Need Reorder'
                ELSE 'Stock Available'
            END AS Stock_Status
        FROM material m
        LEFT JOIN inventory_transaction it
            ON m.Material_ID = it.Material_ID
        GROUP BY
            m.Material_ID, m.Material_Name, m.Material_Category,
            m.Unit_of_Measure, m.Reorder_Level
        ORDER BY m.Material_ID
        """
    )
    st.subheader("Filter Material Berdasarkan Kota Supplier")
    city_options = get_values("SELECT City FROM location ORDER BY City")
    selected_city = st.selectbox(
        "Pilih kota supplier",
        ["Semua Kota"] + city_options,
        key="inventory_city_filter"
    )
    if selected_city == "Semua Kota":
        city_materials = read_query(
            """
            SELECT DISTINCT m.Material_ID, m.Material_Name, s.Supplier_Name,
                   l.City, l.State, COALESCE(st.Current_Stock, 0) AS Current_Stock,
                   m.Unit_of_Measure
            FROM material m
            JOIN purchase p ON p.Material_ID = m.Material_ID
            JOIN supplier s ON s.Supplier_ID = p.Supplier_ID
            JOIN location l ON l.City = s.City
            LEFT JOIN (
                SELECT Material_ID, SUM(Inventory_Quantity) AS Current_Stock
                FROM inventory_transaction GROUP BY Material_ID
            ) st ON st.Material_ID = m.Material_ID
            ORDER BY l.City, m.Material_Name, s.Supplier_Name
            """
        )
    else:
        city_materials = read_query(
            """
            SELECT DISTINCT m.Material_ID, m.Material_Name, s.Supplier_Name,
                   l.City, l.State, COALESCE(st.Current_Stock, 0) AS Current_Stock,
                   m.Unit_of_Measure
            FROM material m
            JOIN purchase p ON p.Material_ID = m.Material_ID
            JOIN supplier s ON s.Supplier_ID = p.Supplier_ID
            JOIN location l ON l.City = s.City
            LEFT JOIN (
                SELECT Material_ID, SUM(Inventory_Quantity) AS Current_Stock
                FROM inventory_transaction GROUP BY Material_ID
            ) st ON st.Material_ID = m.Material_ID
            WHERE l.City = %s
            ORDER BY m.Material_Name, s.Supplier_Name
            """,
            (selected_city,)
        )
    if city_materials.empty:
        st.info("Belum ada material yang memiliki transaksi purchase dari kota ini.")
    else:
        st.dataframe(city_materials, use_container_width=True, hide_index=True)
    st.caption("Catatan: filter kota menunjukkan material yang pernah dibeli dari supplier di kota tersebut. Current Stock tetap merupakan total stok material dari seluruh penerimaan, bukan stok per kota.")

    st.subheader("Current Stock")
    st.dataframe(stock, use_container_width=True, hide_index=True)

    st.subheader("Riwayat Pergerakan Inventory")
    history = read_query(
        """
        SELECT
            it.Inventory_Transaction_ID,
            it.Inventory_Transaction_Date,
            it.Material_ID,
            m.Material_Name,
            it.Inventory_Quantity,
            it.Warehouse,
            it.Purchase_ID
        FROM inventory_transaction it
        JOIN material m ON it.Material_ID = m.Material_ID
        ORDER BY it.Inventory_Transaction_Date DESC
        """
    )
    st.dataframe(history, use_container_width=True, hide_index=True)

    st.divider()
    st.subheader("Update / Delete Inventory Transaction")
    transaction_ids = get_values(
        "SELECT Inventory_Transaction_ID FROM inventory_transaction ORDER BY Inventory_Transaction_ID"
    )

    if transaction_ids:
        selected_transaction = st.selectbox(
            "Pilih Inventory Transaction ID", transaction_ids
        )
        current = read_query(
            "SELECT * FROM inventory_transaction WHERE Inventory_Transaction_ID=%s",
            (selected_transaction,)
        ).iloc[0]

        col1, col2 = st.columns(2)
        with col1:
            st.markdown("**Update transaksi**")
            with st.form("update_inventory_form"):
                new_date = st.date_input(
                    "Tanggal transaksi",
                    value=pd.to_datetime(current["Inventory_Transaction_Date"]).date()
                )
                new_qty = st.number_input(
                    "Jumlah diterima", min_value=0.01, step=1.0,
                    value=float(current["Inventory_Quantity"])
                )
                new_warehouse = st.text_input(
                    "Warehouse", value=current["Warehouse"]
                )
                update_button = st.form_submit_button("Update Inventory Transaction")

                if update_button:
                    conn = None
                    try:
                        conn = get_connection()
                        cursor = conn.cursor()
                        if current["Purchase_ID"]:
                            cursor.execute(
                                """
                                SELECT Purchase_Quantity
                                FROM purchase WHERE Purchase_ID=%s
                                """,
                                (current["Purchase_ID"],)
                            )
                            ordered = float(cursor.fetchone()[0])
                            cursor.execute(
                                """
                                SELECT COALESCE(SUM(Inventory_Quantity), 0)
                                FROM inventory_transaction
                                WHERE Purchase_ID=%s
                                  AND Inventory_Transaction_ID <> %s
                                """,
                                (current["Purchase_ID"], selected_transaction)
                            )
                            other_received = float(cursor.fetchone()[0])
                            if other_received + float(new_qty) > ordered:
                                raise ValueError(
                                    "Total penerimaan tidak boleh melebihi jumlah pembelian."
                                )

                        cursor.execute(
                            """
                            UPDATE inventory_transaction
                            SET Inventory_Transaction_Date=%s,
                                Inventory_Quantity=%s,
                                Warehouse=%s
                            WHERE Inventory_Transaction_ID=%s
                            """,
                            (new_date, float(new_qty), new_warehouse.strip(), selected_transaction)
                        )
                        if current["Purchase_ID"]:
                            update_purchase_status(cursor, current["Purchase_ID"])
                        conn.commit()
                        cursor.close()
                        st.success("Inventory transaction berhasil di-update.")
                        refresh()
                    except Exception as e:
                        if conn:
                            conn.rollback()
                        show_error(e)
                    finally:
                        if conn:
                            conn.close()

        with col2:
            st.markdown("**Delete transaksi**")
            st.warning(
                "Menghapus penerimaan akan mengurangi stok dan memperbarui status purchase."
            )
            if st.button("Hapus Inventory Transaction", type="primary"):
                conn = None
                try:
                    conn = get_connection()
                    cursor = conn.cursor()
                    purchase_id = current["Purchase_ID"]
                    cursor.execute(
                        "DELETE FROM inventory_transaction WHERE Inventory_Transaction_ID=%s",
                        (selected_transaction,)
                    )
                    if purchase_id:
                        update_purchase_status(cursor, purchase_id)
                    conn.commit()
                    cursor.close()
                    st.success("Inventory transaction berhasil dihapus.")
                    refresh()
                except Exception as e:
                    if conn:
                        conn.rollback()
                    show_error(e)
                finally:
                    if conn:
                        conn.close()
    else:
        st.info("Belum ada inventory transaction.")


# =========================================================
# 8. MASTER DATA: MATERIAL DAN SUPPLIER
# =========================================================
elif page == "Master Data":
    st.title("Master Data")
    tab_material, tab_supplier, tab_location = st.tabs(
        ["Material", "Supplier", "Location"]
    )

    with tab_material:
        st.subheader("Data Material")
        material_df = read_query("SELECT * FROM material ORDER BY Material_ID")
        st.dataframe(material_df, use_container_width=True, hide_index=True)

        add_tab, edit_tab, delete_tab = st.tabs(
            ["Insert Material", "Update Material", "Delete Material"]
        )

        categories = [
            "Plastic", "Metal", "Electrical", "Insulation",
            "Hardware", "Packaging"
        ]
        units = ["Pcs", "Kg", "Set"]
        statuses = ["Active", "Inactive"]

        with add_tab:
            with st.form("add_material_form"):
                material_id = st.text_input("Material ID", placeholder="RM030")
                material_name = st.text_input("Material Name")
                category = st.selectbox("Category", categories)
                unit = st.selectbox("Unit of Measure", units)
                unit_cost = st.number_input("Standard Unit Cost", min_value=0, step=10)
                reorder = st.number_input("Reorder Level", min_value=0, step=1)
                status = st.selectbox("Material Status", statuses)
                submitted = st.form_submit_button("Tambah Material")
                if submitted:
                    try:
                        execute_query(
                            """
                            INSERT INTO material
                            (Material_ID, Material_Name, Material_Category,
                             Unit_of_Measure, Standard_Unit_Cost, Reorder_Level,
                             Material_Status)
                            VALUES (%s, %s, %s, %s, %s, %s, %s)
                            """,
                            (
                                material_id.strip().upper(), material_name.strip(),
                                category, unit, int(unit_cost), int(reorder), status
                            )
                        )
                        st.success("Material berhasil ditambahkan.")
                        refresh()
                    except Error as e:
                        show_error(e)

        with edit_tab:
            ids = get_values("SELECT Material_ID FROM material ORDER BY Material_ID")
            if ids:
                chosen = st.selectbox("Pilih Material ID", ids, key="edit_material_id")
                row = read_query(
                    "SELECT * FROM material WHERE Material_ID=%s", (chosen,)
                ).iloc[0]
                with st.form("edit_material_form"):
                    name = st.text_input("Material Name", value=row["Material_Name"])
                    cat = st.selectbox("Category", categories, index=categories.index(row["Material_Category"]))
                    unit = st.selectbox("Unit of Measure", units, index=units.index(row["Unit_of_Measure"]))
                    cost = st.number_input("Standard Unit Cost", min_value=0, step=10, value=int(row["Standard_Unit_Cost"]))
                    reorder = st.number_input("Reorder Level", min_value=0, step=1, value=int(row["Reorder_Level"]))
                    status = st.selectbox("Material Status", statuses, index=statuses.index(row["Material_Status"]))
                    submitted = st.form_submit_button("Update Material")
                    if submitted:
                        try:
                            execute_query(
                                """
                                UPDATE material SET Material_Name=%s,
                                    Material_Category=%s, Unit_of_Measure=%s,
                                    Standard_Unit_Cost=%s, Reorder_Level=%s,
                                    Material_Status=%s
                                WHERE Material_ID=%s
                                """,
                                (name.strip(), cat, unit, int(cost), int(reorder), status, chosen)
                            )
                            st.success("Material berhasil di-update.")
                            refresh()
                        except Error as e:
                            show_error(e)
            else:
                st.info("Belum ada material.")

        with delete_tab:
            ids = get_values("SELECT Material_ID FROM material ORDER BY Material_ID")
            if ids:
                chosen = st.selectbox("Pilih Material ID yang akan dihapus", ids, key="delete_material_id")
                st.warning("Material yang sudah dipakai pada purchase atau inventory tidak dapat dihapus.")
                if st.button("Hapus Material"):
                    try:
                        execute_query("DELETE FROM material WHERE Material_ID=%s", (chosen,))
                        st.success("Material berhasil dihapus.")
                        refresh()
                    except Error as e:
                        show_error(e)

    with tab_supplier:
        st.subheader("Data Supplier")
        supplier_df = read_query(
            """
            SELECT s.*, l.State
            FROM supplier s
            LEFT JOIN location l ON s.City = l.City
            ORDER BY s.Supplier_ID
            """
        )
        st.dataframe(supplier_df, use_container_width=True, hide_index=True)

        add_tab, edit_tab, delete_tab = st.tabs(
            ["Insert Supplier", "Update Supplier", "Delete Supplier"]
        )
        supplier_categories = [
            "Electrical Components", "Plastic Components", "Metal Components",
            "Electrical and Plastic Components", "Plastic Raw Material",
            "Metal Raw Material", "Heating Components", "Geyser Components",
            "Insulation Material", "Packaging Components", "Hardware Components",
            "Packaging Materials", "Printing and Labels"
        ]

        cities = get_values("SELECT City FROM location ORDER BY City")

        with add_tab:
            with st.form("add_supplier_form"):
                supplier_id = st.text_input("Supplier ID", placeholder="S030")
                supplier_name = st.text_input("Supplier Name")
                category = st.selectbox("Supplier Category", supplier_categories)
                location_choice = st.selectbox(
                    "City / Location",
                    cities + ["+ Tambah City dan State Baru"]
                )
                if location_choice == "+ Tambah City dan State Baru":
                    new_city = st.text_input("Nama City Baru")
                    new_state = st.text_input("State Baru")
                else:
                    new_city = ""
                    new_state = ""
                payment_days = st.number_input("Payment Terms (Days)", min_value=0, step=1)
                status = st.selectbox("Supplier Status", statuses)
                submitted = st.form_submit_button("Tambah Supplier")
                if submitted:
                    conn = None
                    try:
                        if not supplier_id.strip() or not supplier_name.strip():
                            raise ValueError("Supplier ID dan Supplier Name wajib diisi.")
                        conn = get_connection()
                        cursor = conn.cursor()
                        if location_choice == "+ Tambah City dan State Baru":
                            if not new_city.strip() or not new_state.strip():
                                raise ValueError("City dan State baru wajib diisi.")
                            city = new_city.strip()
                            cursor.execute(
                                "INSERT INTO location (City, State) VALUES (%s, %s)",
                                (city, new_state.strip())
                            )
                        else:
                            city = location_choice
                        cursor.execute(
                            """
                            INSERT INTO supplier
                            (Supplier_ID, Supplier_Name, Supplier_Category,
                             City, Payment_Terms_Days, Supplier_Status)
                            VALUES (%s, %s, %s, %s, %s, %s)
                            """,
                            (supplier_id.strip().upper(), supplier_name.strip(),
                             category, city, int(payment_days), status)
                        )
                        conn.commit()
                        cursor.close()
                        st.success("Supplier berhasil ditambahkan.")
                        refresh()
                    except Exception as e:
                        if conn:
                            conn.rollback()
                        show_error(e)
                    finally:
                        if conn:
                            conn.close()

        with edit_tab:
            ids = get_values("SELECT Supplier_ID FROM supplier ORDER BY Supplier_ID")
            if ids:
                chosen = st.selectbox("Pilih Supplier ID", ids, key="edit_supplier_id")
                row = read_query(
                    "SELECT * FROM supplier WHERE Supplier_ID=%s", (chosen,)
                ).iloc[0]
                with st.form("edit_supplier_form"):
                    name = st.text_input("Supplier Name", value=row["Supplier_Name"])
                    cat = st.selectbox("Supplier Category", supplier_categories, index=supplier_categories.index(row["Supplier_Category"]))
                    city = st.selectbox("City", cities, index=cities.index(row["City"]))
                    days = st.number_input("Payment Terms (Days)", min_value=0, step=1, value=int(row["Payment_Terms_Days"]))
                    status = st.selectbox("Supplier Status", statuses, index=statuses.index(row["Supplier_Status"]))
                    submitted = st.form_submit_button("Update Supplier")
                    if submitted:
                        try:
                            execute_query(
                                """
                                UPDATE supplier SET Supplier_Name=%s,
                                    Supplier_Category=%s, City=%s,
                                    Payment_Terms_Days=%s, Supplier_Status=%s
                                WHERE Supplier_ID=%s
                                """,
                                (name.strip(), cat, city, int(days), status, chosen)
                            )
                            st.success("Supplier berhasil di-update.")
                            refresh()
                        except Error as e:
                            show_error(e)
            else:
                st.info("Belum ada supplier.")

        with delete_tab:
            ids = get_values("SELECT Supplier_ID FROM supplier ORDER BY Supplier_ID")
            if ids:
                chosen = st.selectbox("Pilih Supplier ID yang akan dihapus", ids, key="delete_supplier_id")
                st.warning("Supplier yang sudah digunakan dalam purchase tidak dapat dihapus.")
                if st.button("Hapus Supplier"):
                    try:
                        execute_query("DELETE FROM supplier WHERE Supplier_ID=%s", (chosen,))
                        st.success("Supplier berhasil dihapus.")
                        refresh()
                    except Error as e:
                        show_error(e)

    with tab_location:
        st.subheader("Data Location")
        st.caption("Kelola daftar City dan State yang menjadi referensi lokasi supplier.")
        location_df = read_query("SELECT * FROM location ORDER BY City")
        st.dataframe(location_df, use_container_width=True, hide_index=True)

        loc_add, loc_edit, loc_delete = st.tabs(
            ["Tambah Location", "Update Location", "Hapus Location"]
        )
        with loc_add:
            with st.form("add_location_form"):
                city_new = st.text_input("City", key="new_location_city")
                state_new = st.text_input("State", key="new_location_state")
                submitted = st.form_submit_button("Tambah City dan State")
                if submitted:
                    try:
                        if not city_new.strip() or not state_new.strip():
                            raise ValueError("City dan State wajib diisi.")
                        execute_query(
                            "INSERT INTO location (City, State) VALUES (%s, %s)",
                            (city_new.strip(), state_new.strip())
                        )
                        st.success("Location berhasil ditambahkan.")
                        refresh()
                    except Exception as e:
                        show_error(e)

        with loc_edit:
            location_cities = get_values("SELECT City FROM location ORDER BY City")
            if location_cities:
                chosen_city = st.selectbox("Pilih City", location_cities, key="edit_location_city")
                loc_row = read_query(
                    "SELECT * FROM location WHERE City=%s", (chosen_city,)
                ).iloc[0]
                with st.form("edit_location_form"):
                    state_edit = st.text_input("State", value=loc_row["State"])
                    submitted = st.form_submit_button("Update Location")
                    if submitted:
                        try:
                            execute_query(
                                "UPDATE location SET State=%s WHERE City=%s",
                                (state_edit.strip(), chosen_city)
                            )
                            st.success("Location berhasil di-update.")
                            refresh()
                        except Exception as e:
                            show_error(e)
            else:
                st.info("Belum ada data location.")

        with loc_delete:
            location_cities = get_values("SELECT City FROM location ORDER BY City")
            if location_cities:
                city_delete = st.selectbox("Pilih City yang akan dihapus", location_cities, key="delete_location_city")
                st.warning("City yang masih digunakan oleh supplier tidak dapat dihapus karena foreign key.")
                if st.button("Hapus Location"):
                    try:
                        execute_query("DELETE FROM location WHERE City=%s", (city_delete,))
                        st.success("Location berhasil dihapus.")
                        refresh()
                    except Exception as e:
                        show_error(e)
            else:
                st.info("Belum ada data location.")


st.sidebar.divider()
st.sidebar.caption("Raw Material Purchase & Inventory Management")
