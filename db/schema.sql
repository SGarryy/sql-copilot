CREATE DATABASE IF NOT EXISTS sql_copilot_db
    CHARACTER SET utf8mb4
    COLLATE utf8mb4_unicode_ci;

USE sql_copilot_db;

CREATE TABLE IF NOT EXISTS customers (
    customer_id INT AUTO_INCREMENT PRIMARY KEY,
    full_name VARCHAR(120) NOT NULL,
    email VARCHAR(160) NOT NULL UNIQUE,
    segment ENUM('Enterprise', 'Mid-Market', 'SMB', 'Consumer') NOT NULL,
    city VARCHAR(80) NOT NULL,
    country VARCHAR(80) NOT NULL,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS products (
    product_id INT AUTO_INCREMENT PRIMARY KEY,
    sku VARCHAR(40) NOT NULL UNIQUE,
    name VARCHAR(140) NOT NULL,
    category ENUM('Electronics', 'Software', 'Office', 'Accessories', 'Home') NOT NULL,
    unit_price DECIMAL(10, 2) NOT NULL,
    cost_price DECIMAL(10, 2) NOT NULL
);

CREATE TABLE IF NOT EXISTS orders (
    order_id INT AUTO_INCREMENT PRIMARY KEY,
    customer_id INT NOT NULL,
    order_date DATE NOT NULL,
    status ENUM('completed', 'processing', 'cancelled', 'refunded') NOT NULL,
    shipping_date DATE NULL,
    total_amount DECIMAL(12, 2) NOT NULL,
    CONSTRAINT fk_orders_customer FOREIGN KEY (customer_id) REFERENCES customers(customer_id)
);

CREATE TABLE IF NOT EXISTS order_items (
    item_id INT AUTO_INCREMENT PRIMARY KEY,
    order_id INT NOT NULL,
    product_id INT NOT NULL,
    quantity INT NOT NULL,
    unit_price DECIMAL(10, 2) NOT NULL,
    CONSTRAINT fk_items_order FOREIGN KEY (order_id) REFERENCES orders(order_id),
    CONSTRAINT fk_items_product FOREIGN KEY (product_id) REFERENCES products(product_id)
);

CREATE TABLE IF NOT EXISTS payments (
    payment_id INT AUTO_INCREMENT PRIMARY KEY,
    order_id INT NOT NULL,
    payment_method ENUM('credit_card', 'bank_transfer', 'paypal', 'wire') NOT NULL,
    payment_status ENUM('paid', 'pending', 'failed', 'refunded') NOT NULL,
    paid_amount DECIMAL(12, 2) NOT NULL,
    paid_at DATETIME NOT NULL,
    CONSTRAINT fk_payments_order FOREIGN KEY (order_id) REFERENCES orders(order_id)
);

CREATE TABLE IF NOT EXISTS refunds (
    refund_id INT AUTO_INCREMENT PRIMARY KEY,
    order_id INT NOT NULL,
    refund_amount DECIMAL(12, 2) NOT NULL,
    reason VARCHAR(160) NOT NULL,
    refunded_at DATETIME NOT NULL,
    CONSTRAINT fk_refunds_order FOREIGN KEY (order_id) REFERENCES orders(order_id)
);

CREATE TABLE IF NOT EXISTS users (
    user_id INT AUTO_INCREMENT PRIMARY KEY,
    username VARCHAR(64) NOT NULL UNIQUE,
    password_hash VARCHAR(255) NOT NULL,
    role ENUM('analyst', 'admin') NOT NULL,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS audit_logs (
    log_id BIGINT AUTO_INCREMENT PRIMARY KEY,
    username VARCHAR(64) NOT NULL,
    question TEXT NOT NULL,
    generated_sql TEXT NULL,
    status ENUM('success', 'repaired', 'blocked', 'failed') NOT NULL,
    error_detail TEXT NULL,
    retries_used INT NOT NULL DEFAULT 0,
    latency_ms DOUBLE NOT NULL DEFAULT 0.0,
    model_used VARCHAR(80) NOT NULL DEFAULT '',
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX idx_orders_date ON orders(order_date);
CREATE INDEX idx_orders_customer ON orders(customer_id);
CREATE INDEX idx_items_order ON order_items(order_id);
CREATE INDEX idx_items_product ON order_items(product_id);
CREATE INDEX idx_payments_order ON payments(order_id);
CREATE INDEX idx_refunds_order ON refunds(order_id);
CREATE INDEX idx_audit_status_created ON audit_logs(status, created_at);

CREATE USER IF NOT EXISTS 'readonly_agent'@'localhost' IDENTIFIED BY 'readonly_pass_123';
GRANT SELECT ON sql_copilot_db.customers TO 'readonly_agent'@'localhost';
GRANT SELECT ON sql_copilot_db.products TO 'readonly_agent'@'localhost';
GRANT SELECT ON sql_copilot_db.orders TO 'readonly_agent'@'localhost';
GRANT SELECT ON sql_copilot_db.order_items TO 'readonly_agent'@'localhost';
GRANT SELECT ON sql_copilot_db.payments TO 'readonly_agent'@'localhost';
GRANT SELECT ON sql_copilot_db.refunds TO 'readonly_agent'@'localhost';
FLUSH PRIVILEGES;
