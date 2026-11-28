import os
from pathlib import Path

class FileLock:
    def __init__(self,root,name='worker.lock'):self.path=Path(root)/name
    def __enter__(self):
        self.file=self.path.open('a+b');self.file.seek(0);self.file.write(b'1');self.file.flush();self.file.seek(0)
        try:
            if os.name=='nt':
                import msvcrt;msvcrt.locking(self.file.fileno(),msvcrt.LK_NBLCK,1)
            else:
                import fcntl;fcntl.flock(self.file,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except OSError:self.file.close();raise RuntimeError('이미 실행 중인 프로세스가 있습니다.')from None
        return self
    def __exit__(self,*args):self.file.close()
