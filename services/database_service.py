import logging
import os

import oracledb
import pandas as pd

from config import config

logger = logging.getLogger(__name__)

# Initialize Oracle Client in thick mode to support all password verifier types
# If you have Oracle Instant Client installed in a custom location, set ORACLE_CLIENT_LIB environment variable
oracle_client_lib = os.getenv('ORACLE_CLIENT_LIB', None)

try:
    if oracle_client_lib:
        oracledb.init_oracle_client(lib_dir=oracle_client_lib)
        logger.info(f"Oracle Client initialized in thick mode from: {oracle_client_lib}")
    else:
        oracledb.init_oracle_client()
        logger.info("Oracle Client initialized in thick mode")
except Exception as e:
    logger.error(f"Failed to initialize Oracle Client in thick mode: {e}")
    logger.error("")
    logger.error("=" * 70)
    logger.error("ORACLE INSTANT CLIENT REQUIRED")
    logger.error("=" * 70)
    logger.error("Your database uses a password verifier type not supported in thin mode.")
    logger.error("")
    logger.error("To fix this, install Oracle Instant Client:")
    logger.error("1. Download from: https://www.oracle.com/database/technologies/instant-client/winx64-64-downloads.html")
    logger.error("2. Extract to a folder (e.g., C:\\oracle\\instantclient_19_21)")
    logger.error("3. Add the folder to your PATH, OR")
    logger.error("4. Set environment variable: ORACLE_CLIENT_LIB=C:\\oracle\\instantclient_19_21")
    logger.error("=" * 70)
    raise

QUERY = '''
select distinct 
    oss.id as PROJECT_OBJID_STR,
    oss.name as PROJECT_NAME,
    stg.ORDEREXTERNALID as ORDER_NUMBER,
    oss.OBJID as PROJECT_ID,
    Upper(o3.value) as ACTION,
    o2.value as OFFNET_PROVIDER
from WAIT_FOR_ALL_OFFNET_STG stg 
inner join oss_attribute_store o1 on stg.ORDEREXTERNALID=o1.value and o1.code='OrderExternalID'
inner join oss_attribute_store o2 on o1.PARENT_ID=o2.PARENT_ID and o2.code like 'offnetProvider%'
inner join oss_attribute_store o3 on o1.PARENT_ID=o3.PARENT_ID and o3.code like 'offnetAction[%'
inner join SC_PROJECT_ORDER_INSTANCE oss on oss.OBJID=o1.PARENT_ID
where (stg.SAO_STATUS='COMPLETE' or stg.WORKMATE_STATUS='Completed')
and oss.name = stg.name
'''


class DatabaseService:

    def __init__(self):

        self.username = config["DATABASE"]["USERNAME"]
        self.password = config["DATABASE"]["PASSWORD"]
        self.hostname = config["DATABASE"]["HOSTNAME"]
        self.port = config["DATABASE"]["PORT"]
        self.service_name = config["DATABASE"]["SERVICE_NAME"]

    def get_connection(self):

        dsn = oracledb.makedsn(
            self.hostname,
            self.port,
            service_name=self.service_name
        )

        return oracledb.connect(
            user=self.username,
            password=self.password,
            dsn=dsn
        )

    def fetch_projects(self):

        connection = self.get_connection()

        try:

            df = pd.read_sql(QUERY, connection)

            logger.info(f"Fetched {len(df)} projects")

            return df

        finally:
            connection.close()
