// production 배포 틀. 서버·경로·자격증명은 Jenkins 설정에서 받는다.
//   DEPLOY_AGENT    배포를 도는 에이전트 라벨
//   DEPLOY_DIR      compose 파일과 .env 가 있는 폴더
//   IMAGE           배포할 이미지 저장소(태그 제외)
pipeline {
    agent { label "${env.DEPLOY_AGENT}" }

    options {
        disableConcurrentBuilds()
        timeout(time: 10, unit: 'MINUTES')
    }

    parameters {
        string(name: 'TAG', defaultValue: 'latest', description: '배포할 이미지 태그(커밋 SHA 권장)')
    }

    stages {
        stage('production') {
            steps {
                dir("${env.DEPLOY_DIR}") {
                    sh '''
                        set -eu
                        export APP_IMAGE="$IMAGE:$TAG"
                        docker compose pull web worker
                        docker compose run --rm web python manage.py migrate --noinput
                        docker compose run --rm web python manage.py kit_check --deploy
                        docker compose up -d --wait web worker
                    '''
                }
            }
        }
    }
}
