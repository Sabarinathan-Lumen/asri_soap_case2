import zeep
from zeep import Client
from zeep.transports import Transport
from zeep.plugins import HistoryPlugin
from requests import Session
from lxml import etree
import logging
import json
import os
from datetime import datetime, timedelta

# Enable debug logging to see SOAP messages
# Uncomment to enable detailed SOAP request/response logging
# logging.basicConfig(level=logging.INFO)
# logging.getLogger('zeep').setLevel(logging.DEBUG)

# --- CONFIGURATION ---

# Login Service (to get fresh tokens)
LOGIN_WSDL = "http://amd-odoprod.level3.com:80/dop/security/LoginService?wsdl"
LOGIN_USER = "your-login-user"
LOGIN_PASS = "your-login-password"

# Token cache file
TOKEN_CACHE_FILE = "c:\\Project\\token_cache.json"
TOKEN_VALIDITY_HOURS = 72  # Try cached tokens up to 72 hours old

# UpdateProject Service Configuration
PROJECT_WSDL = "http://amd-odoprod.level3.com/aff/ProjectStoreSvc?wsdl"
PROJECT_WSSE_USER = "AFFSuper"

# UpdateResource Service Configuration  
RESOURCE_WSDL = "http://amd-armprod.level3.com:80/arm-odo-webservice/services/ODOServices.wsdl"
RESOURCE_WSSE_USER = "l3svc.AFFSuper"
RESOURCE_WSSE_PASSWORD = "your-wsse-password"
RESOURCE_SECURITY_TOKEN = "your-resource-security-token"


def get_valid_token():
    """
    Get a valid token. Checks cache first, if expired or missing, gets a new one.
    Returns the token and session object.
    """
    cached_token = None
    cached_session = None
    
    # Check if we have a cached token
    if os.path.exists(TOKEN_CACHE_FILE):
        try:
            with open(TOKEN_CACHE_FILE, 'r') as f:
                cache = json.load(f)
            
            # Check if token is still within validity period
            token_time = datetime.fromisoformat(cache['timestamp'])
            age_hours = (datetime.now() - token_time).total_seconds() / 3600
            
            if age_hours < TOKEN_VALIDITY_HOURS:
                hours_left = TOKEN_VALIDITY_HOURS - int(age_hours)
                print(f"✓ Using cached token (age: {int(age_hours)}h, expires in: {hours_left}h)")
                # Create session with cached cookies if available
                session = Session()
                if 'cookies' in cache:
                    session.cookies.update(cache['cookies'])
                return cache['token'], session
            else:
                print(f"⚠ Cached token is {int(age_hours)}h old (expired), will try to get new token...")
                # Store for fallback
                cached_token = cache['token']
                cached_session = Session()
                if 'cookies' in cache:
                    cached_session.cookies.update(cache['cookies'])
        except Exception as e:
            print(f"⚠ Error reading cache: {e}")
    
    # Try to get a new token
    print("--- Getting New Token (Valid for 72hrs) ---")
    try:
        session = Session()
        transport = Transport(session=session)
        login_client = Client(wsdl=LOGIN_WSDL, transport=transport)
        
        # Login to get token
        login_response = login_client.service.login(
            userID=LOGIN_USER,
            password=LOGIN_PASS
        )
        
        print("✓ Login successful!")
        print(f"Login Response: {login_response}")
        
        # Cache the token
        cache_data = {
            'token': str(login_response) if login_response else 'session_established',
            'timestamp': datetime.now().isoformat(),
            'cookies': dict(session.cookies)
        }
        
        with open(TOKEN_CACHE_FILE, 'w') as f:
            json.dump(cache_data, f, indent=2)
        
        print(f"✓ Token cached to {TOKEN_CACHE_FILE}")
        return cache_data['token'], session
        
    except Exception as e:
        error_msg = str(e)
        if 'Failed to resolve' in error_msg or 'getaddrinfo failed' in error_msg:
            print(f"✗ Network Error: Cannot reach authentication server")
            print(f"  → Please check:")
            print(f"     1. VPN connection is active")
            print(f"     2. You're on the corporate network")
            print(f"     3. Server is accessible: {LOGIN_WSDL.split('?')[0]}")
            
            # Fallback to cached token if available
            if cached_token:
                print(f"\n  → Falling back to cached token (may still work)...")
                return cached_token, cached_session
        else:
            print(f"✗ Login failed: {e}")
        
        raise


def create_wsse_header(username, password, must_understand=True):
    """
    Create WS-Security header for SOAP authentication
    """
    if must_understand:
        header_element = etree.Element(
            "{http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-wssecurity-secext-1.0.xsd}Security",
            attrib={"{http://schemas.xmlsoap.org/soap/envelope/}mustUnderstand": "1"}
        )
    else:
        header_element = etree.Element(
            "{http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-wssecurity-secext-1.0.xsd}Security"
        )
    
    user_token_elem = etree.SubElement(
        header_element, 
        "{http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-wssecurity-secext-1.0.xsd}UsernameToken"
    )
    user_token_elem.set(
        "{http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-wssecurity-utility-1.0.xsd}Id", 
        "UsernameToken-Python-Request"
    )
    
    user_node = etree.SubElement(
        user_token_elem, 
        "{http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-wssecurity-secext-1.0.xsd}Username"
    )
    user_node.text = username
    
    pass_node = etree.SubElement(
        user_token_elem, 
        "{http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-wssecurity-secext-1.0.xsd}Password"
    )
    pass_node.set("Type", "http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-username-token-profile-1.0#PasswordText")
    pass_node.text = password
    
    return header_element


def create_request_header(security_token):
    """
    Create request header with security token for ARM ODO service
    """
    header_element = etree.Element(
        "{http://oss.amdocs.com/commonheader/1}requestHeader"
    )
    
    token_node = etree.SubElement(
        header_element,
        "{http://oss.amdocs.com/commonheader/1}securityToken"
    )
    token_node.text = security_token
    
    return header_element


def update_project(project_id, action="Provide", characteristic_name="LastCompleteNotification", characteristic_value="Y"):
    """
    Update Project using ProjectStoreSvc WSDL
    
    Args:
        project_id: Project ID (e.g., "Project12496794")
        action: Action type (default: "Provide")
        characteristic_name: Characteristic name (default: "LastCompleteNotification")
        characteristic_value: Characteristic value (default: "Y")
    """
    print(f"\n{'='*60}")
    print("UPDATE PROJECT")
    print(f"{'='*60}")
    print(f"Project ID: {project_id}")
    print(f"Action: {action}")
    print(f"Characteristic: {characteristic_name} = {characteristic_value}")
    print(f"WSDL: {PROJECT_WSDL}")
    print()
    
    try:
        # Get valid token (from cache or new login)
        token, session = get_valid_token()
        
        # Create session and client
        transport = Transport(session=session)
        client = Client(wsdl=PROJECT_WSDL, transport=transport)
        
        # Create WS-Security header using the fresh token
        wsse_header = create_wsse_header(PROJECT_WSSE_USER, token)
        
        # Build the request payload
        # The structure follows the XML: updateProjectRequest -> project -> (ID, action, characteristics)
        payload = {
            'updateProjectRequest': {
                'project': {
                    'ID': project_id,
                    'action': action,
                    'characteristics': {
                        'Characteristics': [
                            {
                                'name': characteristic_name,
                                'value': characteristic_value
                            }
                        ]
                    }
                }
            }
        }
        
        print("→ Sending updateProject request...")
        response = client.service.updateProject(**payload, _soapheaders=[wsse_header])
        
        print("✓ Project update successful!")
        print(f"Response: {response}")
        return response
        
    except zeep.exceptions.Fault as fault:
        print("✗ SOAP Fault occurred")
        print(f"  Fault Code: {fault.code}")
        print(f"  Fault Message: {fault.message}")
        if hasattr(fault, 'detail'):
            print(f"  Fault Detail: {fault.detail}")
        raise
    except Exception as e:
        print(f"✗ ERROR: {e}")
        raise


def update_resource_by_project(parent_project_name, service_order_id, order_action="CREATE"):
    """
    Update Resource by Project using ARM ODO WSDL
    
    Args:
        parent_project_name: Parent project name (e.g., "554723035")
        service_order_id: Service order ID (e.g., "6036508_554723035_Offnet Service Design_1_1")
        order_action: Order action (default: "CREATE")
    """
    print(f"\n{'='*60}")
    print("UPDATE RESOURCE BY PROJECT (ARM ODO)")
    print(f"{'='*60}")
    print(f"Parent Project Name: {parent_project_name}")
    print(f"Service Order ID: {service_order_id}")
    print(f"Order Action: {order_action}")
    print(f"WSDL: {RESOURCE_WSDL}")
    print()
    
    try:
        # Get valid token (from cache or new login) for RESOURCE service auth too
        token, auth_session = get_valid_token()
        
        # Create session and client with history plugin to capture raw messages
        session = Session()
        transport = Transport(session=session)
        history = HistoryPlugin()
        client = Client(wsdl=RESOURCE_WSDL, transport=transport, plugins=[history])
        
        # Create WS-Security header (without mustUnderstand for ARM ODO) using fresh token
        wsse_header = create_wsse_header(RESOURCE_WSSE_USER, token, must_understand=False)
        
        # Create request header with security token
        request_header = create_request_header(RESOURCE_SECURITY_TOKEN)
        
        # Build the request payload using factory for proper typing
        factory = client.type_factory('ns0')
        
        request_obj = factory.UpdateResourceByProjectRequestType(
            parentProjectName=parent_project_name,
            serviceOrderId=service_order_id,
            orderAction=order_action
        )
        
        print(f"→ Sending updateResourceByProject request...")
        print(f"  Order Action: {order_action}")
        
        try:
            response = client.service.updateResourceByProject(
                request=request_obj,
                _soapheaders=[wsse_header, request_header]
            )
            
            # Print the sent request for debugging
            if history.last_sent:
                print("\n  Sent SOAP Request:")
                print(etree.tostring(history.last_sent["envelope"], pretty_print=True, encoding='unicode')[:2000])
            
            print("✓ Resource update successful!")
            print(f"Response: {response}")
            return response
        except Exception as e:
            # Catch any parsing error and show raw response
            if 'errorcode' in str(e) or 'Unexpected element' in str(e):
                print("⚠ Server returned an error response...")
                
                # Print the raw SOAP response to extract error details
                if history.last_received:
                    response_xml = etree.tostring(history.last_received["envelope"], pretty_print=True, encoding='unicode')
                    
                    # Try to extract error details
                    try:
                        import re
                        error_code = re.search(r'<.*?errorcode>(.*?)</.*?errorcode>', response_xml, re.IGNORECASE)
                        error_msg = re.search(r'<.*?errormessage>(.*?)</.*?errormessage>', response_xml, re.IGNORECASE)
                        
                        if error_code and error_msg:
                            print(f"\n  Server Error {error_code.group(1)}: {error_msg.group(1)}")
                            print(f"\n  → This may indicate:")
                            print(f"     1. Invalid orderAction value (server may not accept 'CREATE')")
                            print(f"     2. Invalid project/order IDs for this operation")
                            print(f"     3. Additional authentication or permissions required")
                            print(f"\n  → Try checking with API documentation for valid orderAction values")
                    except:
                        pass
            raise
        
    except zeep.exceptions.Fault as fault:
        print("✗ SOAP Fault occurred")
        print(f"  Fault Code: {fault.code}")
        print(f"  Fault Message: {fault.message}")
        if hasattr(fault, 'detail'):
            print(f"  Fault Detail: {fault.detail}")
        raise
    except Exception as e:
        print(f"✗ ERROR: {e}")
        raise


def main():
    """
    Main execution function - runs both operations with test data
    """
    print("\n" + "="*60)
    print("SOAP AUTOMATION - UPDATE PROJECT & RESOURCE")
    print("="*60)
    
    # --- Test Data from User Requirements ---
    
    # Test data for updateProject
    project_data = {
        "project_id": "Project14298910",
        "action": "Modify"
    }
    
    # Test data for updateResourceByProject
    resource_data = {
        "parent_project_name": "556815697",
        "service_order_id": "6923771_556815697_Offnet Service Modify_1_1",
        "order_action": "MODIFY"
    }
    
    # --- Execute Operations ---
    
    success_count = 0
    fail_count = 0
    
    # Operation 1: Update Project
    try:
        print("\n[1/2] Executing Update Project...")
        update_project(
            project_id=project_data["project_id"],
            action=project_data["action"]
        )
        success_count += 1
    except Exception as e:
        print(f"Failed to update project: {e}")
        fail_count += 1
    
    # Operation 2: Update Resource by Project
    try:
        print("\n[2/2] Executing Update Resource by Project...")
        update_resource_by_project(
            parent_project_name=resource_data["parent_project_name"],
            service_order_id=resource_data["service_order_id"],
            order_action=resource_data["order_action"]
        )
        success_count += 1
    except Exception as e:
        print(f"Failed to update resource: {e}")
        fail_count += 1
    
    # --- Summary ---
    print(f"\n{'='*60}")
    print("EXECUTION SUMMARY")
    print(f"{'='*60}")
    print(f"✓ Successful: {success_count}")
    print(f"✗ Failed: {fail_count}")
    print(f"{'='*60}\n")


if __name__ == "__main__":
    main()
