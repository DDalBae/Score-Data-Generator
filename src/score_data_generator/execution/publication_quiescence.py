"""Pure acknowledgement binding shared by normal and recovery publication."""
import os
import time
from score_data_generator.contracts import canonical_sha256
from score_data_generator.filesystem.safety import IntegrityError


def check_quiescence(ack, context, *, error_prefix):
    now = time.time()
    valid = (type(ack) is dict and ack.get('schema_version') == 'omr_publication_scan_quiescence_v1'
        and ack.get('run_root') == context['run_root'] and ack.get('sample_id') == context['sample_id']
        and ack.get('review_sha256') == canonical_sha256(context)
        and type(ack.get('worker_pid')) is int and ack['worker_pid'] == os.getpid()
        and type(ack.get('expires_at')) in (int, float) and now < ack['expires_at'] <= now + 60
        and type(ack.get('open_task_readers')) is int and ack['open_task_readers'] == 0
        and type(ack.get('active_task_scans')) is int and ack['active_task_scans'] == 0
        and ack.get('single_writer_lock') is True and type(ack.get('ownership_token')) is str
        and bool(ack['ownership_token']))
    if not valid:
        raise IntegrityError(error_prefix + '_SCANNER_QUIESCENCE')
