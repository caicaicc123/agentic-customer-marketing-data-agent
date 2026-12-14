SET NAMES utf8mb4;

CREATE DATABASE IF NOT EXISTS dw
    DEFAULT CHARACTER SET utf8mb4
    COLLATE utf8mb4_general_ci;

GRANT ALL PRIVILEGES ON dw.* TO 'atguigu'@'%';

USE dw;

DROP TABLE IF EXISTS ads_cust_info_d;
DROP TABLE IF EXISTS dws_cust_fin_d;
DROP TABLE IF EXISTS dwd_cust_hold_d;
DROP TABLE IF EXISTS dwd_cust_tran_d;
DROP TABLE IF EXISTS dws_cust_aset_d;
DROP TABLE IF EXISTS dim_branch;
DROP TABLE IF EXISTS dim_public;
DROP TABLE IF EXISTS dim_product;

CREATE TABLE dim_product
(
    prdt_id          VARCHAR(12) PRIMARY KEY COMMENT '产品ID',
    prdt_name        VARCHAR(100) COMMENT '产品名称',
    sor_prdt_id      VARCHAR(12) COMMENT '产品代码',
    market_id        VARCHAR(50) COMMENT '市场代码',
    prdt_type_id     VARCHAR(12) COMMENT '产品二级分类ID',
    prdt_type_name   VARCHAR(40) COMMENT '产品二级分类名称',
    up_prdt_type_id  VARCHAR(12) COMMENT '产品一级分类ID',
    up_prdt_type_name VARCHAR(40) COMMENT '产品一级分类名称',
    INDEX idx_dim_product_name (prdt_name),
    INDEX idx_dim_product_sor_code (sor_prdt_id),
    INDEX idx_dim_product_type (prdt_type_id, up_prdt_type_id)
) ENGINE = InnoDB
  DEFAULT CHARSET = utf8mb4;

CREATE TABLE ads_cust_info_d
(
    data_dt     CHAR(8) NOT NULL COMMENT '日期，格式yyyyMMdd',
    pty_id      VARCHAR(32) NOT NULL COMMENT '客户号',
    sor_pty_id  VARCHAR(32) NOT NULL COMMENT '经纪客户号',
    cust_lvl_cd VARCHAR(12) NOT NULL COMMENT '客户等级代码',
    cust_status VARCHAR(12) NOT NULL COMMENT '账户状态代码',
    cust_type   CHAR(1) NOT NULL COMMENT '客户类型',
    prov_name   VARCHAR(50) NOT NULL COMMENT '省份',
    city_name   VARCHAR(50) NOT NULL COMMENT '城市',
    birth_dt    CHAR(8) NOT NULL COMMENT '出生日期',
    cust_age    INT NOT NULL COMMENT '年龄',
    name        VARCHAR(40) NOT NULL COMMENT '姓名',
    gender_cd   VARCHAR(12) NOT NULL COMMENT '性别代码',
    edu_cd      VARCHAR(32) NOT NULL COMMENT '学历代码',
    prof_cd     VARCHAR(100) NOT NULL COMMENT '职业类型编码',
    org_id      VARCHAR(100) NOT NULL COMMENT '所属营业部ID',
    PRIMARY KEY (data_dt, pty_id),
    INDEX idx_ads_customer_org (org_id),
    INDEX idx_ads_customer_province_city (prov_name, city_name)
) ENGINE = InnoDB
  DEFAULT CHARSET = utf8mb4;

CREATE TABLE dws_cust_fin_d
(
    data_dt     CHAR(8) NOT NULL COMMENT '日期，格式yyyyMMdd',
    pty_id      VARCHAR(32) NOT NULL COMMENT '客户号',
    sys_source  VARCHAR(20) NOT NULL COMMENT '系统来源：普通(nm)、信用(fc)',
    cash_in     DECIMAL(20, 4) COMMENT '现金转入',
    cash_out    DECIMAL(20, 4) COMMENT '现金转出',
    tran_in     DECIMAL(20, 4) COMMENT '证券转入、托管转入、转托转入',
    tran_out    DECIMAL(20, 4) COMMENT '证券转出、托管转出、转托转出',
    assign_in   DECIMAL(20, 4) COMMENT '指定转入',
    assign_out  DECIMAL(20, 4) COMMENT '撤指定转出',
    PRIMARY KEY (data_dt, pty_id, sys_source),
    INDEX idx_customer_fin_pty (pty_id, data_dt)
) ENGINE = InnoDB
  DEFAULT CHARSET = utf8mb4;

CREATE TABLE dwd_cust_hold_d
(
    data_dt     CHAR(8) NOT NULL COMMENT '日期，格式yyyyMMdd',
    pty_id      VARCHAR(32) NOT NULL COMMENT '客户号',
    prdt_id     VARCHAR(12) NOT NULL COMMENT '产品ID',
    sys_source  VARCHAR(20) NOT NULL COMMENT '系统来源：普通(nm)、信用(fc)',
    ccy         VARCHAR(12) NOT NULL COMMENT '币种：0人民币；1美元；2港币',
    hold_cnt    DECIMAL(20, 4) COMMENT '持有份额',
    mkt_val     DECIMAL(20, 4) COMMENT '持有市值',
    PRIMARY KEY (data_dt, pty_id, prdt_id, sys_source, ccy),
    INDEX idx_customer_hold_product (prdt_id, data_dt),
    INDEX idx_customer_hold_pty (pty_id, data_dt)
) ENGINE = InnoDB
  DEFAULT CHARSET = utf8mb4;

CREATE TABLE dwd_cust_tran_d
(
    _row_id     BIGINT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT '导入行主键',
    data_dt     CHAR(8) NOT NULL COMMENT '日期，格式yyyyMMdd',
    pty_id      VARCHAR(32) NOT NULL COMMENT '客户号',
    prdt_id     VARCHAR(12) NOT NULL COMMENT '产品ID',
    sys_source  VARCHAR(20) NOT NULL COMMENT '系统来源：普通(nm)、信用(fc)',
    ccy         VARCHAR(12) NOT NULL COMMENT '币种：0人民币；1美元；2港币',
    buy_cnt     INT COMMENT '买入次数',
    buy_mnt     DECIMAL(20, 4) COMMENT '买入数量',
    buy_rake    DECIMAL(20, 4) COMMENT '买入佣金',
    buy_amt     DECIMAL(20, 4) COMMENT '买入金额',
    buy_fare    DECIMAL(20, 4) COMMENT '买入费用',
    sell_cnt    INT COMMENT '卖出次数',
    sell_mnt    DECIMAL(20, 4) COMMENT '卖出数量',
    sell_rake   DECIMAL(20, 4) COMMENT '卖出佣金',
    sell_amt    DECIMAL(20, 4) COMMENT '卖出金额',
    sell_fare   DECIMAL(20, 4) COMMENT '卖出费用',
    PRIMARY KEY (_row_id),
    INDEX idx_customer_tran_pty_date (pty_id, data_dt),
    INDEX idx_customer_tran_product_date (prdt_id, data_dt),
    INDEX idx_customer_tran_natural_key (data_dt, pty_id, prdt_id, sys_source, ccy)
) ENGINE = InnoDB
  DEFAULT CHARSET = utf8mb4;

CREATE TABLE dws_cust_aset_d
(
    data_dt      CHAR(8) NOT NULL COMMENT '日期，格式yyyyMMdd',
    pty_id       VARCHAR(32) NOT NULL COMMENT '客户号',
    nm_tot_aset  DECIMAL(20, 4) COMMENT '普通账户总资产',
    nm_bal       DECIMAL(20, 4) COMMENT '普通账户现金资产',
    fc_pur_aset  DECIMAL(20, 4) COMMENT '信用账户净资产',
    fc_bal       DECIMAL(20, 4) COMMENT '信用账户现金资产',
    PRIMARY KEY (data_dt, pty_id),
    INDEX idx_customer_asset_pty (pty_id, data_dt)
) ENGINE = InnoDB
  DEFAULT CHARSET = utf8mb4;

CREATE TABLE dim_public
(
    code         VARCHAR(12) NOT NULL COMMENT '标准字典码',
    code_type_id VARCHAR(6) NOT NULL COMMENT '标准字典码类型',
    `describe`   VARCHAR(50) NOT NULL COMMENT '标准字典描述',
    PRIMARY KEY (code, code_type_id),
    INDEX idx_dim_public_type_describe (code_type_id, `describe`)
) ENGINE = InnoDB
  DEFAULT CHARSET = utf8mb4;

CREATE TABLE dim_branch
(
    data_dt     CHAR(8) NOT NULL COMMENT '日期，格式yyyyMMdd',
    org_id      VARCHAR(50) NOT NULL COMMENT '营业部ID',
    org_name    VARCHAR(100) NOT NULL COMMENT '营业部名称',
    up_org_id   VARCHAR(50) NOT NULL COMMENT '上级机构ID',
    up_org_name VARCHAR(100) NOT NULL COMMENT '上级机构名称',
    PRIMARY KEY (data_dt, org_id),
    INDEX idx_dim_branch_parent (up_org_id)
) ENGINE = InnoDB
  DEFAULT CHARSET = utf8mb4;
