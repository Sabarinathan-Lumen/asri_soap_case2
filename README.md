# asri_soap_case2

Enterprise-grade automation for updating projects and resources via SOAP services.

## Overview

This production-ready application automates two critical SOAP operations:

1. **Update Project** - Updates project information using ProjectStoreSvc
2. **Update Resource by Project** - Updates inventory status in ARM ODO service

## Architecture

The application follows a modular, service-oriented architecture:

```
asri_soap_case2/
├── config.ini.example      # Template config (copy to config.ini)
├── config.py               # Configuration loader
├── start_update.py         # Main entry point
├── services/               # Service layer
│   ├── __init__.py
│   ├── auth_service.py     # Authentication & token management
│   ├── database_service.py # Oracle database queries
│   ├── project_service.py  # Project update operations
│   ├── resource_service.py # Resource update operations
│   └── wsse_service.py     # WS-Security header generation
├── logs/                   # Application logs
├── legacy/                 # Legacy monolithic code (archived)
└── docs/                   # Documentation
```

## Prerequisites

### Required Python Packages

```bash
pip install zeep requests lxml pandas oracledb
```

### Oracle Instant Client

For database connectivity, Oracle Instant Client is required:

1. Download from: https://www.oracle.com/database/technologies/instant-client/downloads.html
2. Extract to: `C:\oracle\instantclient_23_0` (or update path in `database_service.py`)
3. Ensure the path is correct in the initialization code

## Configuration

All configuration is centralized in `config.ini`, which is **not** committed to the repository. Copy the template and fill in your values:

```bash
copy config.ini.example config.ini
```

> **Security note:** `config.ini`, `token_cache.json`, `logs/`, and `legacy/` are excluded via `.gitignore` because they contain live credentials and tokens. Never commit them.


### Authentication
- Login service credentials for token generation
- Token caching with 72-hour validity

### Project Service
- WSDL endpoint for ProjectStoreSvc
- WS-Security username

### Resource Service (ARM ODO)
- WSDL endpoint for ODOServices
- WS-Security username
- WSSE password: **Dynamically generated** from LoginService token (auto-refresh ✅)
- Resource identifier: **Static service identifier** from ARM ODO admins (environment-specific)

### Database
- Oracle database connection parameters
- Service name and credentials

## Usage

### Production Run

```bash
python start_update.py
```

The application will:
1. Authenticate and obtain/cache a valid token
2. Query the database for projects requiring updates
3. Process each project:
   - Update project characteristics
   - Update resource inventory status
4. Log all operations to `logs/update_resource.log`

### Logging

Logs are written to both console and file:
- **File**: `logs/update_resource.log`
- **Format**: `%(asctime)s | %(levelname)s | %(message)s`
- **Level**: INFO (configurable in config.ini)

### Token Caching

The application intelligently manages authentication tokens:
- Tokens are cached in `token_cache.json`
- Valid for 72 hours
- Automatic refresh when expired
- Includes session cookies for persistent authentication

## Service Components

### AuthService
Handles login and token management with intelligent caching.

```python
auth_service = AuthService()
token, session = auth_service.get_valid_session()
```

### DatabaseService
Executes Oracle queries to fetch projects requiring updates.

```python
db_service = DatabaseService()
projects = db_service.fetch_projects()
```

### ProjectService
Updates project characteristics via ProjectStoreSvc.

```python
project_service = ProjectService(session)
response = project_service.update_project(
    token=token,
    project_id="Project12496794",
    action="Provide"
)
```

### ResourceService
Updates resource inventory via ARM ODO service.

```python
resource_service = ResourceService()
response = resource_service.update_resource_by_project(
    token=token,
    parent_project_name="554723035",
    service_order_id="6036508_554723035_Offnet Service Design_1_1",
    order_action="CREATE"
)
```

### WSSEService
Creates WS-Security headers and request headers for SOAP authentication.

```python
from services.wsse_service import WSSEService

# Create WS-Security header
wsse_header = WSSEService.create_wsse_header(username, password)

# Create request header with security token
request_header = WSSEService.create_request_header(security_token)
```

## Error Handling

The application includes comprehensive error handling:
- SOAP faults are logged with fault codes and messages
- Database connection errors with detailed diagnostics
- Network errors with fallback to cached tokens
- Per-project exception handling to continue processing

## Production Features

✅ **Modular Architecture**: Clean separation of concerns  
✅ **Configuration Management**: Centralized config.ini  
✅ **Intelligent Token Caching**: Reduces authentication overhead  
✅ **Comprehensive Logging**: File + console output  
✅ **Error Recovery**: Continues processing on individual failures  
✅ **Database Integration**: Oracle thick mode support  
✅ **Security**: WS-Security headers for SOAP authentication  
✅ **Legacy Preservation**: Original code archived in legacy/  

## Migration from Legacy

The original monolithic `update_project_and_resource.py` has been refactored into this production-ready structure. The legacy code is preserved in the `legacy/` folder for reference.

### Key Improvements
- **Modularity**: Services are now independent, testable components
- **Configuration**: Externalized to config.ini (no hardcoded values)
- **Maintainability**: Clear separation of authentication, database, and SOAP operations
- **Logging**: Structured logging with file output
- **Error Handling**: Robust exception handling per service
- **Scalability**: Easy to extend with new services or operations

## Troubleshooting

### Token Issues
Check `token_cache.json` - delete to force fresh login

### Database Connection
Verify Oracle Instant Client path in `database_service.py`

### SOAP Errors
Enable DEBUG logging in config.ini:
```ini
[APP]
LOG_LEVEL=DEBUG
```

## Support

For issues or questions, refer to the logs in `logs/update_resource.log`
)
```

## SOAP Request Structure

### Update Project Request

```xml
<soapenv:Envelope>
   <soapenv:Header>
      <wsse:Security mustUnderstand="1">
         <wsse:UsernameToken>
            <wsse:Username>AFFSuper</wsse:Username>
            <wsse:Password>...</wsse:Password>
         </wsse:UsernameToken>
      </wsse:Security>
   </soapenv:Header>
   <soapenv:Body>
      <proj:updateProject>
         <proj:updateProjectRequest>
            <proj:project>
               <proj1:ID>Project12496794</proj1:ID>
               <proj1:action>Provide</proj1:action>
               <proj1:characteristics>
                  <char:Characteristics>
                     <char:name>LastCompleteNotification</char:name>
                     <char:value>Y</char:value>
                  </char:Characteristics>
               </proj1:characteristics>
            </proj:project>
         </proj:updateProjectRequest>
      </proj:updateProject>
   </soapenv:Body>
</soapenv:Envelope>
```

### Update Resource by Project Request

```xml
<soap:Envelope>
   <SOAP-ENV:Header>
      <wsse:Security>
         <wsse:UsernameToken>
            <wsse:Username>l3svc.AFFSuper</wsse:Username>
            <wsse:Password>...</wsse:Password>
         </wsse:UsernameToken>
      </wsse:Security>
      <ns:requestHeader>
         <ns:securityToken>...</ns:securityToken>
      </ns:requestHeader>
   </SOAP-ENV:Header>
   <soap:Body>
      <updateResourceByProjectRequest>
         <request>
            <parentProjectName>554723035</parentProjectName>
            <serviceOrderId>6036508_554723035_Offnet Service Design_1_1</serviceOrderId>
            <orderAction>CREATE</orderAction>
         </request>
      </updateResourceByProjectRequest>
   </soap:Body>
</soap:Envelope>
```

## Error Handling

The script handles:
- SOAP Faults (with detailed fault code and message)
- Network errors
- Authentication failures
- Invalid parameters

All errors are logged with descriptive messages.

## Output Example

```
============================================================
SOAP AUTOMATION - UPDATE PROJECT & RESOURCE
============================================================

[1/2] Executing Update Project...
============================================================
UPDATE PROJECT
============================================================
Project ID: Project12496794
Action: Provide
Characteristic: LastCompleteNotification = Y
WSDL: http://amd-odoprod.level3.com/aff/ProjectStoreSvc?wsdl

→ Sending updateProject request...
✓ Project update successful!
Response: ...

[2/2] Executing Update Resource by Project...
============================================================
UPDATE RESOURCE BY PROJECT (ARM ODO)
============================================================
Parent Project Name: 554723035
Service Order ID: 6036508_554723035_Offnet Service Design_1_1
Order Action: CREATE
WSDL: http://amd-armprod.level3.com:80/arm-odo-webservice/services/ODOServices.wsdl

→ Sending updateResourceByProject request...
✓ Resource update successful!
Response: ...

============================================================
EXECUTION SUMMARY
============================================================
✓ Successful: 2
✗ Failed: 0
============================================================
```

## Notes

- The script uses encrypted passwords/tokens stored in the configuration
- WS-Security headers are automatically constructed
- Both operations can be run independently or together
- Error details include SOAP fault codes and messages for debugging
