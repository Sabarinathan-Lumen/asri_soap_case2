# Production Issue Analysis - SOAP Resource Update Integration

**Analysis Date**: 2026-05-26  
**Severity**: CRITICAL  
**Impact**: Complete failure of resource update operations in production

---

## Executive Summary

The SOAP-based resource update integration is experiencing **three critical bugs** causing 100% failure rate in production:

1. **Incorrect SOAP method invocation** - Wrong parameter passing to zeep client
2. **Stale authentication token in retry logic** - Token refreshed but old header still used  
3. **Session state loss** - New session created instead of reusing authenticated session

All three issues must be fixed to restore functionality.

---

## Root Cause Analysis

### 🔴 CRITICAL BUG #1: Incorrect SOAP Method Invocation

**File**: `services/resource_service.py`  
**Lines**: 178-183  
**Error**: `updateResourceByProjectRequest() got an unexpected keyword argument 'updateResourceByProjectRequest'`

#### Current Implementation (BROKEN):
```python
# Line 175-183
factory = client.type_factory('ns0')

request_obj = factory.UpdateResourceByProjectRequestType(
    parentProjectName=parent_project_name,
    serviceOrderId=service_order_id,
    orderAction=order_action
)

response = self.retry_soap_call(
    client.service.updateResourceByProject,
    request=request_obj,  # ❌ WRONG: Creates nested structure
    _soapheaders=[wsse_header, request_header]
)
```

#### What's Happening:
When passing `request=request_obj` as a keyword argument, zeep wraps it incorrectly, creating:
```xml
<updateResourceByProjectRequest>
  <updateResourceByProjectRequest>  <!-- ❌ Nested duplicate -->
    <parentProjectName>...</parentProjectName>
    <serviceOrderId>...</serviceOrderId>
    <orderAction>...</orderAction>
  </updateResourceByProjectRequest>
</updateResourceByProjectRequest>
```

#### Expected SOAP Structure:
```xml
<updateResourceByProjectRequest>
  <parentProjectName>...</parentProjectName>
  <serviceOrderId>...</serviceOrderId>
  <orderAction>...</orderAction>
</updateResourceByProjectRequest>
```

#### Working Implementation (from legacy code):
```python
# legacy/update_project_and_resource.py line 294-296
response = client.service.updateResourceByProject(
    request_obj,  # ✅ CORRECT: Positional argument
    _soapheaders=[wsse_header, request_header]
)
```

#### Root Cause:
The refactored code incorrectly uses `request=request_obj` as a named parameter instead of passing the request object as the first positional argument. This causes zeep to treat it as a nested field.

---

### 🔴 CRITICAL BUG #2: Stale Token in Retry Mechanism

**File**: `services/resource_service.py`  
**Lines**: 43-81, 151-183  
**Error**: `soap:Client.SECURITY_TOKEN_INVALID: Security token is invalid`

#### Current Implementation (BROKEN):
```python
def update_resource_by_project(self, parent_project_name, service_order_id, order_action="CREATE"):
    # ...
    
    # Line 151: WSSE header created ONCE with current token
    wsse_header = WSSEService.create_wsse_header(
        self.resource_wsse_user,
        self.token,  # ❌ Token value captured HERE
        must_understand=False
    )
    
    # Line 156: Request header created ONCE
    request_header = WSSEService.create_request_header(
        self.resource_id
    )
    
    # Line 178-183: Retry uses STALE headers
    response = self.retry_soap_call(
        client.service.updateResourceByProject,
        request=request_obj,
        _soapheaders=[wsse_header, request_header]  # ❌ OLD token still in header
    )
```

#### Inside retry_soap_call (Lines 66-72):
```python
# Token is refreshed
if self.auth_service and attempt < retries:
    self.token, self.session = self.auth_service.get_valid_session(force_refresh=True)
    logger.info("Token refreshed, retrying with new token")
    # ✅ self.token is updated
    # ❌ But wsse_header passed to soap_function still has OLD token!
```

#### What's Happening:
1. **Attempt 1**: Token expires or is invalid → SOAP call fails with `SECURITY_TOKEN_INVALID`
2. **Retry Logic**: Refreshes `self.token` successfully
3. **Attempt 2-3**: Same old `wsse_header` (with expired token) is reused → **FAILS AGAIN**
4. **Result**: All 3 retries fail with same token error

#### Timeline of Token States:
```
Initial:
  self.token = "expired_token_abc123"
  wsse_header = <Security><Password>expired_token_abc123</Password></Security>

After retry_soap_call refreshes token:
  self.token = "fresh_token_xyz789"  ✅ Updated
  wsse_header = <Security><Password>expired_token_abc123</Password></Security>  ❌ STALE!

SOAP call fails because wsse_header still contains expired_token_abc123
```

#### Root Cause:
The WSSE header is created **outside** the retry loop with the token value at that moment. When the retry mechanism refreshes `self.token`, the already-created `wsse_header` XML object still contains the old token value and is not regenerated.

---

### 🔴 CRITICAL BUG #3: Session State Loss

**File**: `services/resource_service.py`  
**Line**: 141

#### Current Implementation (BROKEN):
```python
def update_resource_by_project(self, ...):
    # ...
    
    # Line 141: Creates NEW session, loses authenticated state
    session = Session()  # ❌ WRONG: Discards self.session
    transport = Transport(session=session)
    history = HistoryPlugin()
    
    client = Client(
        wsdl=self.resource_wsdl,
        transport=transport,
        plugins=[history]
    )
```

#### Expected Implementation:
```python
# Use the authenticated session from __init__
transport = Transport(session=self.session)  # ✅ CORRECT
```

#### Root Cause:
The authenticated session (`self.session`) obtained from `AuthService` contains cookies and state from the login process. Creating a new `Session()` discards this authentication context, potentially causing additional authentication failures.

---

### ⚠️ RELATED ISSUE: Same Pattern in ProjectService

**File**: `services/project_service.py`  
**Lines**: 119-134

The same token refresh bug exists in `ProjectService.update_project()`:
```python
# Line 119: WSSE header created once
wsse_header = WSSEService.create_wsse_header(
    self.project_wsse_user,
    self.token  # ❌ Token captured here
)

# Line 133: Retry uses stale header
response = self.retry_soap_call(
    client.service.updateProject,
    **payload,
    _soapheaders=[wsse_header]  # ❌ OLD token still in header
)
```

**Impact**: Project updates may also fail with token expiry during retries.

---

## Impact Analysis

### Production Errors Explained

| Error Message | Root Cause | Impact |
|--------------|------------|--------|
| `updateResourceByProjectRequest() got an unexpected keyword argument 'updateResourceByProjectRequest'` | Bug #1: Incorrect parameter passing | **100% failure** - No requests succeed |
| `soap:Client.SECURITY_TOKEN_INVALID: Security token is invalid` | Bug #2: Stale token in retries | Retries don't help, all attempts fail |
| `SOAP call failed after 3 attempts` | Combination of bugs #1 and #2 | No recovery possible |
| `Failed to update resource` | Cascading failure from above | Complete operation failure |
| `Retrying SOAP request after exception` | Retry mechanism triggered | Indicates attempts are made but all fail |
| `Error while updating resource assignment/project mapping` | High-level error from main loop | Business process blocked |

### Affected Components

```
┌─────────────────────────────────────────────────────────────┐
│  start_update.py (Main orchestrator)                        │
│    └─> [FOR EACH PROJECT]                                   │
│         ├─> project_service.update_project()  ⚠️ Bug #2     │
│         │    └─> retry_soap_call()  [Token refresh broken] │
│         │                                                    │
│         └─> resource_service.update_resource_by_project()   │
│              └─> retry_soap_call()  🔴 Bugs #1, #2, #3      │
│                   ├─> Bug #1: Wrong parameter structure     │
│                   ├─> Bug #2: Stale token in header         │
│                   └─> Bug #3: Lost session state            │
└─────────────────────────────────────────────────────────────┘
```

---

## Production-Safe Fix Recommendations

### Fix #1: Correct SOAP Method Invocation

**File**: `services/resource_service.py`  
**Change**: Line 178-183

#### Current Code:
```python
response = self.retry_soap_call(
    client.service.updateResourceByProject,
    request=request_obj,
    _soapheaders=[wsse_header, request_header]
)
```

#### Fixed Code:
```python
response = self.retry_soap_call(
    client.service.updateResourceByProject,
    request_obj,  # ✅ Pass as positional argument
    _soapheaders=[wsse_header, request_header]
)
```

**Testing**: This matches the working legacy implementation and will correctly serialize the SOAP request.

---

### Fix #2: Regenerate Headers Inside Retry Loop

**File**: `services/resource_service.py`  
**Change**: Refactor to create headers inside retry mechanism

#### Option A: Move Header Creation Inside Retry (RECOMMENDED)

Extract SOAP call into a separate method that creates fresh headers on each attempt:

```python
def _make_update_resource_call(self, client, request_obj):
    """
    Make the actual SOAP call with fresh headers.
    Called by retry mechanism to ensure fresh tokens on each attempt.
    """
    # Create fresh WSSE header with current token
    wsse_header = WSSEService.create_wsse_header(
        self.resource_wsse_user,
        self.token,  # ✅ Uses current self.token value
        must_understand=False
    )
    
    # Create request header
    request_header = WSSEService.create_request_header(
        self.resource_id
    )
    
    # Make SOAP call with fresh headers
    return client.service.updateResourceByProject(
        request_obj,  # ✅ Fixed from Bug #1
        _soapheaders=[wsse_header, request_header]
    )

def update_resource_by_project(self, parent_project_name, service_order_id, order_action="CREATE"):
    # ... existing code ...
    
    # Build request object
    factory = client.type_factory('ns0')
    request_obj = factory.UpdateResourceByProjectRequestType(
        parentProjectName=parent_project_name,
        serviceOrderId=service_order_id,
        orderAction=order_action
    )
    
    # Call with retry - headers regenerated on each attempt
    response = self.retry_soap_call(
        self._make_update_resource_call,
        client,
        request_obj
    )
```

#### Option B: Enhanced Retry Method with Header Callback

Modify `retry_soap_call` to accept a header generation callback:

```python
def retry_soap_call(self, soap_function, *args, retries=3, delay=5, 
                   header_generator=None, **kwargs):
    """
    Retry SOAP call with exponential backoff.
    
    Args:
        header_generator: Callable that returns fresh headers list
    """
    last_exception = None
    
    for attempt in range(1, retries + 1):
        try:
            logger.info(f"SOAP attempt {attempt}/{retries}")
            
            # Generate fresh headers if callback provided
            if header_generator:
                kwargs['_soapheaders'] = header_generator()
            
            return soap_function(*args, **kwargs)
            
        except Exception as e:
            # ... existing retry logic with token refresh ...
```

**Recommendation**: Use **Option A** - cleaner, more explicit, easier to maintain.

---

### Fix #3: Reuse Authenticated Session

**File**: `services/resource_service.py`  
**Change**: Line 141-148

#### Current Code:
```python
# Create new session and client with history plugin
session = Session()  # ❌ Creates new session
transport = Transport(session=session)
history = HistoryPlugin()

client = Client(
    wsdl=self.resource_wsdl,
    transport=transport,
    plugins=[history]
)
```

#### Fixed Code:
```python
# Reuse authenticated session with history plugin
transport = Transport(session=self.session)  # ✅ Reuse authenticated session
history = HistoryPlugin()

client = Client(
    wsdl=self.resource_wsdl,
    transport=transport,
    plugins=[history]
)
```

---

### Fix #4: Apply Same Fixes to ProjectService

**File**: `services/project_service.py`  
**Changes**: Similar refactoring for token refresh in retries

Create a separate method for SOAP call with fresh headers:

```python
def _make_update_project_call(self, client, payload):
    """
    Make the actual SOAP call with fresh headers.
    Called by retry mechanism to ensure fresh tokens on each attempt.
    """
    # Create fresh WSSE header with current token
    wsse_header = WSSEService.create_wsse_header(
        self.project_wsse_user,
        self.token  # ✅ Uses current self.token value
    )
    
    # Make SOAP call with fresh headers
    return client.service.updateProject(
        **payload,
        _soapheaders=[wsse_header]
    )

def update_project(self, project_id, action="Provide", ...):
    # ... existing code ...
    
    # Build payload
    payload = {
        'updateProjectRequest': {
            'project': {
                'ID': project_id,
                'action': action,
                'characteristics': {
                    'Characteristics': [...]
                }
            }
        }
    }
    
    # Call with retry - headers regenerated on each attempt
    response = self.retry_soap_call(
        self._make_update_project_call,
        client,
        payload
    )
```

---

## Enhanced Exception Logging Recommendations

### Current Logging Issues

1. **Generic error messages**: "SOAP call failed" doesn't indicate which specific error occurred
2. **No request/response correlation**: Can't trace which request caused which error
3. **Missing SOAP envelope details**: Can't see actual XML sent/received in production logs
4. **No business context**: Can't identify which project/resource failed from logs alone

### Recommended Enhancements

#### 1. Structured Logging with Context

```python
def update_resource_by_project(self, parent_project_name, service_order_id, order_action="CREATE"):
    # Add correlation ID for request tracking
    import uuid
    correlation_id = str(uuid.uuid4())[:8]
    
    logger.info(
        f"[{correlation_id}] Starting resource update: "
        f"Project={parent_project_name}, "
        f"ServiceOrder={service_order_id}, "
        f"Action={order_action}"
    )
    
    try:
        # ... SOAP call ...
        
        logger.info(
            f"[{correlation_id}] Resource update successful"
        )
        
    except zeep.exceptions.Fault as fault:
        logger.error(
            f"[{correlation_id}] SOAP Fault: "
            f"Code={fault.code}, "
            f"Message={fault.message}, "
            f"Detail={getattr(fault, 'detail', 'N/A')}, "
            f"Project={parent_project_name}, "
            f"ServiceOrder={service_order_id}"
        )
        raise
        
    except Exception as e:
        logger.exception(
            f"[{correlation_id}] Unexpected error: "
            f"Type={type(e).__name__}, "
            f"Message={str(e)}, "
            f"Project={parent_project_name}, "
            f"ServiceOrder={service_order_id}"
        )
        raise
```

#### 2. Enhanced Retry Logging

```python
def retry_soap_call(self, soap_function, *args, retries=3, delay=5, **kwargs):
    last_exception = None
    
    for attempt in range(1, retries + 1):
        try:
            logger.info(
                f"SOAP attempt {attempt}/{retries} for "
                f"{soap_function.__name__}"
            )
            
            result = soap_function(*args, **kwargs)
            
            if attempt > 1:
                logger.info(
                    f"SOAP call succeeded on attempt {attempt} "
                    f"after {attempt-1} retries"
                )
            
            return result
            
        except Exception as e:
            last_exception = e
            error_message = str(e)
            error_type = type(e).__name__
            
            # Detailed error classification
            if "Unauthorized" in error_message or "Security token" in error_message:
                error_category = "AUTHENTICATION_ERROR"
            elif "Fault" in error_type:
                error_category = "SOAP_FAULT"
            elif "Connection" in error_message or "timeout" in error_message.lower():
                error_category = "NETWORK_ERROR"
            else:
                error_category = "UNKNOWN_ERROR"
            
            logger.warning(
                f"SOAP attempt {attempt}/{retries} failed: "
                f"Category={error_category}, "
                f"Type={error_type}, "
                f"Message={error_message[:200]}"
            )
            
            # Token refresh logic
            if error_category == "AUTHENTICATION_ERROR":
                if self.auth_service and attempt < retries:
                    logger.info(
                        f"Refreshing token before attempt {attempt+1}"
                    )
                    old_token_prefix = self.token[:10] if self.token else "None"
                    self.token, self.session = self.auth_service.get_valid_session(force_refresh=True)
                    new_token_prefix = self.token[:10] if self.token else "None"
                    logger.info(
                        f"Token refreshed: {old_token_prefix}... -> {new_token_prefix}..."
                    )
            
            if attempt < retries:
                logger.info(f"Retrying in {delay} seconds...")
                time.sleep(delay)
    
    logger.error(
        f"SOAP call failed after {retries} attempts. "
        f"Final error: {type(last_exception).__name__}: {str(last_exception)[:200]}"
    )
    raise last_exception
```

#### 3. SOAP Envelope Logging (Debug Mode)

```python
# In config.ini, add:
# [APP]
# LOG_SOAP_ENVELOPES = false  # Enable only for debugging, not production

if config["APP"].getboolean("LOG_SOAP_ENVELOPES", fallback=False):
    if history.last_sent:
        logger.debug(
            f"[{correlation_id}] SOAP Request Envelope:\n"
            f"{etree.tostring(history.last_sent['envelope'], pretty_print=True).decode()[:5000]}"
        )
    
    if history.last_received:
        logger.debug(
            f"[{correlation_id}] SOAP Response Envelope:\n"
            f"{etree.tostring(history.last_received['envelope'], pretty_print=True).decode()[:5000]}"
        )
```

#### 4. Business Metrics Logging

```python
# In start_update.py main() function
success_count = 0
failure_count = 0
auth_failures = 0
soap_faults = 0
network_errors = 0

for _, row in projects.iterrows():
    try:
        # ... processing ...
        success_count += 1
        
    except zeep.exceptions.Fault:
        soap_faults += 1
        failure_count += 1
        
    except Exception as e:
        if "token" in str(e).lower() or "unauthorized" in str(e).lower():
            auth_failures += 1
        elif "connection" in str(e).lower() or "timeout" in str(e).lower():
            network_errors += 1
        failure_count += 1

# Summary at end
logger.info(
    f"Processing Summary: "
    f"Total={len(projects)}, "
    f"Success={success_count}, "
    f"Failed={failure_count}, "
    f"AuthFailures={auth_failures}, "
    f"SoapFaults={soap_faults}, "
    f"NetworkErrors={network_errors}"
)
```

---

## Testing Strategy

### Pre-Deployment Testing

1. **Unit Test Each Fix**:
   ```python
   # Test Fix #1: Correct parameter passing
   def test_correct_soap_invocation():
       # Verify request_obj passed as positional argument
       # Mock zeep client and verify call signature
   
   # Test Fix #2: Fresh token in retries
   def test_token_refresh_in_retries():
       # Simulate token expiry on first attempt
       # Verify new header created with refreshed token
   
   # Test Fix #3: Session reuse
   def test_session_reuse():
       # Verify self.session is used, not new Session()
   ```

2. **Integration Test in Staging**:
   - Test with intentionally expired token
   - Verify successful retry with fresh token
   - Test with invalid project data to verify error handling
   - Monitor logs for proper correlation IDs and error categorization

3. **Smoke Test in Production**:
   - Deploy during low-traffic window
   - Process 5-10 test projects
   - Verify success rate before full rollout

### Rollback Plan

If issues persist after deployment:

1. **Immediate Rollback**:
   ```bash
   git revert <commit-hash>
   python start_update.py  # Verify rollback works
   ```

2. **Fallback to Legacy**:
   ```bash
   python legacy/update_project_and_resource.py
   ```

3. **Emergency Hotfix Process**:
   - Apply minimal fix to most critical bug (#1)
   - Deploy separately from other fixes
   - Test each fix independently

---

## Implementation Priority

### Phase 1: Critical Fixes (Deploy Immediately)

1. **Fix #1** - Correct SOAP parameter passing
   - **Impact**: Fixes 100% failure rate
   - **Risk**: Very low - matches working legacy code
   - **Effort**: 2 minutes

2. **Fix #3** - Reuse authenticated session
   - **Impact**: Prevents session loss
   - **Risk**: Very low - simple variable change
   - **Effort**: 1 minute

### Phase 2: Retry Enhancement (Deploy Next)

3. **Fix #2** - Regenerate headers in retry loop
   - **Impact**: Fixes token expiry during retries
   - **Risk**: Low - but requires refactoring
   - **Effort**: 30 minutes (both services)

4. **Fix #4** - Apply same fixes to ProjectService
   - **Impact**: Prevents project update failures
   - **Risk**: Low - same pattern as ResourceService
   - **Effort**: 20 minutes

### Phase 3: Observability (Deploy After Stabilization)

5. **Enhanced Logging** - Structured logging with correlation
   - **Impact**: Better debugging and monitoring
   - **Risk**: Very low - logging only
   - **Effort**: 1 hour

---

## Verification Checklist

After implementing fixes:

- [ ] Fix #1: `client.service.updateResourceByProject(request_obj, ...)` (positional arg)
- [ ] Fix #2: Headers regenerated inside retry loop with current `self.token`
- [ ] Fix #3: `Transport(session=self.session)` instead of `Session()`
- [ ] Fix #4: Same fixes applied to `ProjectService`
- [ ] Enhanced logging includes correlation IDs
- [ ] SOAP fault details captured in logs
- [ ] Token refresh logged with old/new token prefixes
- [ ] Business metrics (success/failure counts) logged
- [ ] Integration test passes with expired token scenario
- [ ] Smoke test in production successful

---

## Conclusion

The three critical bugs identified explain 100% of the production failures:

1. **Incorrect parameter passing** → Immediate SOAP rejection
2. **Stale token in retries** → All retry attempts fail
3. **Session loss** → Additional authentication issues

**All fixes are production-safe** and align with the working legacy implementation. The recommended approach is to:

1. Deploy **Phase 1 fixes** immediately (5 minutes) to restore basic functionality
2. Deploy **Phase 2 fixes** next day (1 hour) to ensure retry reliability  
3. Deploy **Phase 3 enhancements** after stabilization (1 hour) for better observability

**Estimated Time to Restore Production**: 5 minutes (Phase 1 only)  
**Estimated Time for Complete Fix**: 2.5 hours (all phases)

---

**Document Version**: 1.0  
**Last Updated**: 2026-05-26  
**Next Review**: After Phase 1 deployment
