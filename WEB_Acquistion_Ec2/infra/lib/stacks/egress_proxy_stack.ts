import * as cdk from 'aws-cdk-lib';
import * as ec2 from 'aws-cdk-lib/aws-ec2';
import * as ecs from 'aws-cdk-lib/aws-ecs';
import { Construct } from 'constructs';
import { EcsServiceConstruct } from '../constructs/ecs_service';
import { createTaskRole } from '../constructs/iam_role';
import { EGRESS_PROXY_PORT } from '../config/constants';

export interface EgressProxyStackProps extends cdk.StackProps {
  vpc: ec2.Vpc;
  cluster: ecs.Cluster;
  redisUrl: string;
}

export class EgressProxyStack extends cdk.Stack {
  public readonly serviceConstruct: EcsServiceConstruct;

  constructor(scope: Construct, id: string, props: EgressProxyStackProps) {
    super(scope, id, props);

    const taskRole = createTaskRole(this, { serviceName: 'egress-proxy' });

    this.serviceConstruct = new EcsServiceConstruct(this, 'EgressProxy', {
      cluster: props.cluster,
      serviceName: 'egress-proxy',
      image: ecs.ContainerImage.fromAsset('../', { file: 'egress_proxy/Dockerfile' }),
      containerPort: EGRESS_PROXY_PORT,
      taskRole,
      environment: {
        REDIS_URL: props.redisUrl,
        LISTEN_PORT: String(EGRESS_PROXY_PORT),
      },
      cpu: 256,
      memoryLimitMiB: 512,
    });
  }
}
