"""
Check OrderActionEnum values
"""
import zeep
from zeep import Client
from zeep.transports import Transport
from requests import Session

try:
    session = Session()
    transport = Transport(session=session)
    client = Client(wsdl="http://amd-armprod.level3.com:80/arm-odo-webservice/services/ODOServices.wsdl", transport=transport)
    
    # Get the OrderActionEnum
    factory = client.type_factory('ns0')
    
    print("OrderActionEnum values:")
    print("="*60)
    
    # Try to access the enum
    try:
        # Get the type
        order_action_enum = client.wsdl.types.get_type('{http://com/amdocs/level3/arm/odo/webservices/type}OrderActionEnum')
        print(f"Type: {order_action_enum}")
        print(f"Enumeration values: {order_action_enum.accepted_values if hasattr(order_action_enum, 'accepted_values') else 'N/A'}")
    except Exception as e:
        print(f"Error getting enum: {e}")
        
except Exception as e:
    print(f"Error: {e}")
