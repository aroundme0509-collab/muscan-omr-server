import uuid

MESSAGES={
 'INVALID_REQUEST':(400,'요청 형식이 올바르지 않습니다.'),'UNAUTHENTICATED':(401,'앱 인증을 확인할 수 없습니다.'),
 'CLOCK_SKEW':(400,'기기 시간을 확인하고 인증을 다시 시도합니다.'),
 'FORBIDDEN':(403,'이 작업의 권한이 없습니다.'),'NOT_FOUND':(404,'작업을 찾을 수 없습니다.'),
 'IDEMPOTENCY_CONFLICT':(409,'같은 요청 키에 다른 입력을 사용할 수 없습니다.'),
 'BUNDLE_NOT_AVAILABLE':(409,'선택한 모델 묶음이 신규 요청을 받지 않습니다.'),
 'RESULT_NOT_READY':(409,'아직 결과를 준비하고 있습니다.'),'JOB_NOT_CANCELLABLE':(409,'취소 가능한 단계를 지났습니다.'),
 'JOB_NOT_TERMINAL':(409,'먼저 작업을 취소하고 완료를 확인해주세요.'),'JOB_CANCELLED':(409,'취소된 작업입니다.'),
 'RESULT_EXPIRED':(410,'결과 보존기간이 지났습니다.'),'RESULT_DELETED':(410,'삭제된 결과입니다.'),
 'PAYLOAD_TOO_LARGE':(413,'업로드 크기 제한을 초과했습니다.'),'IMAGE_LIMIT_EXCEEDED':(413,'이미지 해상도 제한을 초과했습니다.'),
 'UNSUPPORTED_MEDIA_TYPE':(415,'PNG 또는 JPEG 이미지를 사용해주세요.'),'INVALID_IMAGE':(422,'이미지 규격이나 파일을 확인해주세요.'),
 'INPUT_HASH_MISMATCH':(422,'이미지 무결성 검사에 실패했습니다.'),'RATE_LIMITED':(429,'요청이 많습니다. 잠시 후 다시 시도해주세요.'),
 'QUOTA_EXCEEDED':(429,'사용량 한도에 도달했습니다.'),'ACTIVE_JOB_LIMIT':(429,'진행 중인 작업이 많습니다.'),
 'SERVICE_UNAVAILABLE':(503,'변환 서비스를 잠시 사용할 수 없습니다.'),'NO_SCORE':(422,'읽을 수 있는 악보를 만들지 못했습니다.'),
 'ENGINE_FAILED':(502,'악보 변환에 실패했습니다.'),'INVALID_ENGINE_OUTPUT':(502,'악보 결과의 형식을 확인하지 못했습니다.'),
 'INFERENCE_TIMEOUT':(504,'변환 실행 제한을 초과했습니다.'),'QUEUE_TIMEOUT':(504,'작업 대기 제한을 초과했습니다.'),
 'SERVICE_RESTARTED':(503,'작업자가 중단되어 변환을 마치지 못했습니다.')}

class Problem(Exception):
    def __init__(self,code,retry_after=None):
        self.code=code;self.status,self.message=MESSAGES[code];self.retry_after=retry_after
        self.request_id=str(uuid.uuid4());super().__init__(code)
    def payload(self):
        return dict(type='urn:muscan:problem:'+self.code.lower().replace('_','-'),title=self.message,
                    status=self.status,detail=self.message,instance='urn:uuid:'+self.request_id,code=self.code,
                    request_id=self.request_id,retryable=self.code in {'SERVICE_UNAVAILABLE','SERVICE_RESTARTED','RATE_LIMITED','ENGINE_FAILED','INFERENCE_TIMEOUT','QUEUE_TIMEOUT'})
